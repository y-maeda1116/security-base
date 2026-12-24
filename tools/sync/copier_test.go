package main

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

// copyBetween は、ファイルを1つだけコピーする。
func copyBetween(t *testing.T, srcDir, dstDir, src, dst string) error {
	t.Helper()
	_, err := CopyFiles(srcDir, dstDir, []FileMapping{{Src: src, Dst: dst}})
	return err
}

func TestCopyFile(t *testing.T) {
	tests := []struct {
		name    string
		setup   func(t *testing.T, srcDir, dstDir string)
		wantErr bool
		check   func(t *testing.T, dstDir string)
	}{
		{
			name: "normal copy",
			setup: func(t *testing.T, srcDir, dstDir string) {
				os.WriteFile(filepath.Join(srcDir, "a.yml"), []byte("content"), 0644)
			},
			wantErr: false,
			check: func(t *testing.T, dstDir string) {
				data, err := os.ReadFile(filepath.Join(dstDir, "a.yml"))
				if err != nil {
					t.Fatalf("read dst: %v", err)
				}
				if string(data) != "content" {
					t.Errorf("content = %q, want %q", string(data), "content")
				}
			},
		},
		{
			name: "src not found",
			setup: func(t *testing.T, srcDir, dstDir string) {
				// intentionally do not create source file
			},
			wantErr: true,
		},
		{
			name: "dst directory auto-created",
			setup: func(t *testing.T, srcDir, dstDir string) {
				os.WriteFile(filepath.Join(srcDir, "a.yml"), []byte("data"), 0644)
			},
			wantErr: false,
			check: func(t *testing.T, dstDir string) {
				sub := filepath.Join(dstDir, "sub", "dir")
				// copy to nested path
				srcDir := filepath.Join(filepath.Dir(dstDir), "src")
				dstFile := filepath.Join(sub, "a.yml")
				if err := copyBetween(t, srcDir, dstDir, "a.yml", "sub/dir/a.yml"); err != nil {
					t.Fatalf("CopyFile to nested dir: %v", err)
				}
				data, err := os.ReadFile(dstFile)
				if err != nil {
					t.Fatalf("read: %v", err)
				}
				if string(data) != "data" {
					t.Errorf("content = %q, want %q", string(data), "data")
				}
			},
		},
		{
			name: "overwrite existing",
			setup: func(t *testing.T, srcDir, dstDir string) {
				os.WriteFile(filepath.Join(srcDir, "a.yml"), []byte("new"), 0644)
				os.WriteFile(filepath.Join(dstDir, "a.yml"), []byte("old"), 0644)
			},
			wantErr: false,
			check: func(t *testing.T, dstDir string) {
				data, err := os.ReadFile(filepath.Join(dstDir, "a.yml"))
				if err != nil {
					t.Fatalf("read: %v", err)
				}
				if string(data) != "new" {
					t.Errorf("content = %q, want %q", string(data), "new")
				}
			},
		},
		{
			name: "empty file",
			setup: func(t *testing.T, srcDir, dstDir string) {
				os.WriteFile(filepath.Join(srcDir, "empty.yml"), []byte(""), 0644)
			},
			wantErr: false,
			check: func(t *testing.T, dstDir string) {
				data, err := os.ReadFile(filepath.Join(dstDir, "empty.yml"))
				if err != nil {
					t.Fatalf("read: %v", err)
				}
				if len(data) != 0 {
					t.Errorf("len(data) = %d, want 0", len(data))
				}
			},
		},
		{
			name: "permission preserved",
			setup: func(t *testing.T, srcDir, dstDir string) {
				if runtime.GOOS == "windows" {
					t.Skip("permissions not meaningful on Windows")
				}
				os.WriteFile(filepath.Join(srcDir, "perm.yml"), []byte("p"), 0755)
			},
			wantErr: false,
			check: func(t *testing.T, dstDir string) {
				if runtime.GOOS == "windows" {
					return
				}
				info, err := os.Stat(filepath.Join(dstDir, "perm.yml"))
				if err != nil {
					t.Fatalf("stat: %v", err)
				}
				if info.Mode().Perm() != 0755 {
					t.Errorf("perm = %o, want %o", info.Mode().Perm(), 0755)
				}
			},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			base := t.TempDir()
			srcDir := filepath.Join(base, "src")
			dstDir := filepath.Join(base, "dst")
			os.MkdirAll(srcDir, 0755)
			os.MkdirAll(dstDir, 0755)

			tt.setup(t, srcDir, dstDir)

			// Find source files
			entries, _ := os.ReadDir(srcDir)
			for _, e := range entries {
				err := copyBetween(t, srcDir, dstDir, e.Name(), e.Name())
				if (err != nil) != tt.wantErr {
					t.Errorf("CopyFile() error = %v, wantErr %v", err, tt.wantErr)
				}
			}

			if !tt.wantErr && tt.check != nil {
				// For "dst directory auto-created", the check handles its own copy
				if tt.name == "dst directory auto-created" {
					tt.check(t, dstDir)
				} else {
					tt.check(t, dstDir)
				}
			}
		})
	}
}

func TestCopyFiles(t *testing.T) {
	srcDir := t.TempDir()
	dstDir := t.TempDir()

	os.WriteFile(filepath.Join(srcDir, "a.yml"), []byte("aaa"), 0644)
	os.WriteFile(filepath.Join(srcDir, "b.yml"), []byte("bbb"), 0644)

	mappings := []FileMapping{
		{Src: "a.yml", Dst: "a.yml"},
		{Src: "b.yml", Dst: "sub/b.yml"},
	}

	copied, err := CopyFiles(srcDir, dstDir, mappings)
	if err != nil {
		t.Fatalf("CopyFiles() error = %v", err)
	}
	if len(copied) != 2 {
		t.Errorf("len(copied) = %d, want 2", len(copied))
	}

	data, _ := os.ReadFile(filepath.Join(dstDir, "a.yml"))
	if string(data) != "aaa" {
		t.Errorf("a.yml = %q, want %q", string(data), "aaa")
	}

	data, _ = os.ReadFile(filepath.Join(dstDir, "sub", "b.yml"))
	if string(data) != "bbb" {
		t.Errorf("sub/b.yml = %q, want %q", string(data), "bbb")
	}
}

func TestCopyFilesSrcMissing(t *testing.T) {
	srcDir := t.TempDir()
	dstDir := t.TempDir()

	mappings := []FileMapping{
		{Src: "nonexistent.yml", Dst: "nonexistent.yml"},
	}

	_, err := CopyFiles(srcDir, dstDir, mappings)
	if err == nil {
		t.Error("CopyFiles() should return error for missing src")
	}
}

func TestFilterMappings(t *testing.T) {
	mappings := []FileMapping{
		{Src: "a.yml", Dst: "a.yml"},
		{Src: "b.yml", Dst: "dir/b.yml"},
		{Src: "c.yml", Dst: "c.yml"},
	}

	if got := FilterMappings(mappings, nil); len(got) != 3 {
		t.Errorf("no exclude: got %d mappings, want 3", len(got))
	}

	got := FilterMappings(mappings, []string{"dir/b.yml"})
	if len(got) != 2 || got[0].Dst != "a.yml" || got[1].Dst != "c.yml" {
		t.Errorf("exclude dir/b.yml: got %+v", got)
	}
}

func TestRemoveFiles(t *testing.T) {
	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, "configs"), 0750); err != nil {
		t.Fatal(err)
	}
	old := filepath.Join(dir, "configs", "old.json")
	if err := os.WriteFile(old, []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}

	removed, err := RemoveFiles(dir, []string{"configs/old.json", "configs/missing.json"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(removed) != 1 || removed[0] != "configs/old.json" {
		t.Errorf("removed = %v, want [configs/old.json]", removed)
	}
	if _, err := os.Stat(old); !os.IsNotExist(err) {
		t.Errorf("configs/old.json should be removed")
	}
}

func TestRemoveFilesRejectsPathOutsideRepo(t *testing.T) {
	parent := t.TempDir()
	dir := filepath.Join(parent, "repo")
	if err := os.MkdirAll(dir, 0750); err != nil {
		t.Fatal(err)
	}
	outside := filepath.Join(parent, "keep.txt")
	if err := os.WriteFile(outside, []byte("x"), 0600); err != nil {
		t.Fatal(err)
	}

	for _, p := range []string{"../keep.txt", "a/../../keep.txt", outside, ""} {
		if _, err := RemoveFiles(dir, []string{p}); err == nil {
			t.Errorf("RemoveFiles(%q) should fail", p)
		}
	}
	if _, err := os.Stat(outside); err != nil {
		t.Errorf("file outside the repo must not be removed: %v", err)
	}
}

// 対象のパスにシンボリックリンクが含まれていたら、行き先を問わず読み書き・削除しない。
// clone の外だけでなく、中の .git へ向くリンクもあるため。
func TestFileOperationsRejectSymlinks(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("creating symlinks needs extra privileges on Windows")
	}
	links := map[string]func(outside string) string{
		"outside": func(outside string) string { return outside },
		".git":    func(string) string { return ".git" },
	}
	for name, linkTo := range links {
		setup := func(t *testing.T) (repo, other, victim string) {
			t.Helper()
			repo, other = t.TempDir(), t.TempDir()
			outside := t.TempDir()
			if err := os.Mkdir(filepath.Join(repo, ".git"), 0750); err != nil {
				t.Fatal(err)
			}
			to := linkTo(outside)
			victimDir := to
			if !filepath.IsAbs(to) {
				victimDir = filepath.Join(repo, to)
			}
			victim = filepath.Join(victimDir, "a.yml")
			for path, body := range map[string]string{victim: "keep", filepath.Join(other, "a.yml"): "new"} {
				if err := os.WriteFile(path, []byte(body), 0600); err != nil {
					t.Fatal(err)
				}
			}
			if err := os.Symlink(to, filepath.Join(repo, "dir")); err != nil {
				t.Fatal(err)
			}
			if err := os.Symlink(filepath.Join(to, "a.yml"), filepath.Join(repo, "file.yml")); err != nil {
				t.Fatal(err)
			}
			return repo, other, victim
		}
		assertKept := func(t *testing.T, victim string) {
			t.Helper()
			data, err := os.ReadFile(victim)
			if err != nil || string(data) != "keep" {
				t.Errorf("linked file changed: %q, %v", data, err)
			}
		}

		for _, p := range []string{"dir/a.yml", "dir/new/b.yml", "file.yml"} {
			t.Run(name+"/write "+p, func(t *testing.T) {
				repo, other, victim := setup(t)
				if err := copyBetween(t, other, repo, "a.yml", p); err == nil {
					t.Error("expected an error")
				}
				assertKept(t, victim)
			})
			t.Run(name+"/read "+p, func(t *testing.T) {
				repo, other, _ := setup(t)
				if err := copyBetween(t, repo, other, p, "out.yml"); err == nil {
					t.Error("expected an error")
				}
				if _, err := os.Stat(filepath.Join(other, "out.yml")); !os.IsNotExist(err) {
					t.Errorf("out.yml should not be created: %v", err)
				}
			})
		}
		t.Run(name+"/delete through a linked directory", func(t *testing.T) {
			repo, _, victim := setup(t)
			if _, err := RemoveFiles(repo, []string{"dir/a.yml"}); err == nil {
				t.Error("expected an error")
			}
			assertKept(t, victim)
		})
		t.Run(name+"/delete the link itself", func(t *testing.T) {
			repo, _, victim := setup(t)
			if removed, err := RemoveFiles(repo, []string{"file.yml"}); err != nil || len(removed) != 1 {
				t.Errorf("RemoveFiles() = %v, %v", removed, err)
			}
			assertKept(t, victim)
		})
	}
}
