package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

// CopyFile copies src in srcRoot to dst in dstRoot, preserving permissions.
// It creates destination directories as needed. os.Root rejects any access that
// leaves the root, including through symbolic links.
func CopyFile(srcRoot, dstRoot *os.Root, src, dst string) error {
	srcFile, err := srcRoot.Open(src)
	if err != nil {
		return fmt.Errorf("open source: %w", err)
	}
	defer func() { _ = srcFile.Close() }() //nolint:errcheck // 読み込み専用のため Close 失敗は問題ない

	srcInfo, err := srcFile.Stat()
	if err != nil {
		return fmt.Errorf("stat source: %w", err)
	}

	if err := dstRoot.MkdirAll(filepath.Dir(dst), 0750); err != nil {
		return fmt.Errorf("create dst dir: %w", err)
	}

	dstFile, err := dstRoot.OpenFile(dst, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0644)
	if err != nil {
		return fmt.Errorf("open dest: %w", err)
	}

	// Copy data and explicitly check close error to detect partial writes
	_, copyErr := io.Copy(dstFile, srcFile)
	chmodErr := dstFile.Chmod(srcInfo.Mode().Perm())
	closeErr := dstFile.Close()
	if copyErr != nil {
		return fmt.Errorf("copy data: %w", copyErr)
	}
	if chmodErr != nil {
		return fmt.Errorf("chmod dest: %w", chmodErr)
	}
	if closeErr != nil {
		return fmt.Errorf("close dest file: %w", closeErr)
	}

	return nil
}

// CopyFiles copies all mapped files from srcDir to dstDir.
// Returns list of successfully copied relative destination paths.
func CopyFiles(srcDir, dstDir string, mappings []FileMapping) ([]string, error) {
	srcRoot, err := os.OpenRoot(srcDir)
	if err != nil {
		return nil, fmt.Errorf("open source dir: %w", err)
	}
	defer func() { _ = srcRoot.Close() }() //nolint:errcheck // ディレクトリを閉じるだけ
	dstRoot, err := os.OpenRoot(dstDir)
	if err != nil {
		return nil, fmt.Errorf("open dest dir: %w", err)
	}
	defer func() { _ = dstRoot.Close() }() //nolint:errcheck // ディレクトリを閉じるだけ

	var copied []string
	for _, m := range mappings {
		if err := CopyFile(srcRoot, dstRoot, m.Src, m.Dst); err != nil {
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
	root, err := os.OpenRoot(dir)
	if err != nil {
		return nil, fmt.Errorf("open dir: %w", err)
	}
	defer func() { _ = root.Close() }() //nolint:errcheck // ディレクトリを閉じるだけ

	var removed []string
	for _, p := range paths {
		if err := validateRelPath(p); err != nil {
			return nil, fmt.Errorf("remove %s: %w", p, err)
		}
		err := root.Remove(p)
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
