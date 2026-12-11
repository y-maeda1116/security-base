package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

// CopyFile copies a single file from src to dst, preserving permissions.
// It creates destination directories as needed.
func CopyFile(src, dst string) error {
	// src は同期マッピングで指定された信頼された読み込み元のためG304は対象外。
	srcFile, err := os.Open(src) //nolint:gosec
	if err != nil {
		return fmt.Errorf("open source: %w", err)
	}
	defer func() { _ = srcFile.Close() }() //nolint:errcheck // 読み込み専用のため Close 失敗は問題ない

	if err := os.MkdirAll(filepath.Dir(dst), 0750); err != nil {
		return fmt.Errorf("create dst dir: %w", err)
	}

	// dst は同期マッピングで指定された信頼された書き込み先のためG304は対象外。
	dstFile, err := os.OpenFile(dst, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0644) //nolint:gosec
	if err != nil {
		return fmt.Errorf("open dest: %w", err)
	}

	// Copy data and explicitly check close error to detect partial writes
	_, copyErr := io.Copy(dstFile, srcFile)
	closeErr := dstFile.Close()
	if copyErr != nil {
		return fmt.Errorf("copy data: %w", copyErr)
	}
	if closeErr != nil {
		return fmt.Errorf("close dest file: %w", closeErr)
	}

	// Preserve source permissions
	srcInfo, err := os.Stat(src)
	if err != nil {
		return fmt.Errorf("stat source: %w", err)
	}
	if err := os.Chmod(dst, srcInfo.Mode().Perm()); err != nil {
		return fmt.Errorf("chmod dest: %w", err)
	}

	return nil
}

// CopyFiles copies all mapped files from srcDir to dstDir.
// Returns list of successfully copied relative destination paths.
func CopyFiles(srcDir, dstDir string, mappings []FileMapping) ([]string, error) {
	var copied []string

	for _, m := range mappings {
		srcPath := filepath.Join(srcDir, m.Src)
		dstPath := filepath.Join(dstDir, m.Dst)

		if err := CopyFile(srcPath, dstPath); err != nil {
			return nil, fmt.Errorf("copy %s → %s: %w", m.Src, m.Dst, err)
		}
		copied = append(copied, m.Dst)
	}

	return copied, nil
}

// FilterMappings returns the mappings whose destination is not excluded.
func FilterMappings(mappings []FileMapping, exclude []string) []FileMapping {
	if len(exclude) == 0 {
		return mappings
	}
	skip := make(map[string]bool, len(exclude))
	for _, e := range exclude {
		skip[e] = true
	}
	var kept []FileMapping
	for _, m := range mappings {
		if !skip[m.Dst] {
			kept = append(kept, m)
		}
	}
	return kept
}

// RemoveFiles deletes the given repo-relative paths under dir.
// Missing files are ignored. Returns the paths that were actually removed.
func RemoveFiles(dir string, paths []string) ([]string, error) {
	var removed []string
	for _, p := range paths {
		if err := validateRelPath(p); err != nil {
			return nil, fmt.Errorf("remove %s: %w", p, err)
		}
		err := os.Remove(filepath.Join(dir, p))
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, fmt.Errorf("remove %s: %w", p, err)
		}
		removed = append(removed, p)
	}
	return removed, nil
}
