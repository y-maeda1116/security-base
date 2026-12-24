package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestLoadConfig(t *testing.T) {
	tests := []struct {
		name    string
		content string
		wantErr bool
		check   func(t *testing.T, cfg *Config)
	}{
		{
			name: "valid config",
			content: `source:
  owner: y-maeda1116
  repo: security-base
  branch: main
files:
  - src: .github/workflows/ci.yml
    dst: .github/workflows/ci.yml
targets:
  - owner: y-maeda1116
    repo: python-template-base
    branch_prefix: sync/security-base
pr:
  title_prefix: "chore: sync security-base"
`,
			wantErr: false,
			check: func(t *testing.T, cfg *Config) {
				if cfg.Source.Owner != "y-maeda1116" {
					t.Errorf("Source.Owner = %q, want %q", cfg.Source.Owner, "y-maeda1116")
				}
				if cfg.Source.Repo != "security-base" {
					t.Errorf("Source.Repo = %q, want %q", cfg.Source.Repo, "security-base")
				}
				if len(cfg.Files) != 1 {
					t.Fatalf("len(Files) = %d, want 1", len(cfg.Files))
				}
				if cfg.Files[0].Src != ".github/workflows/ci.yml" {
					t.Errorf("Files[0].Src = %q, want %q", cfg.Files[0].Src, ".github/workflows/ci.yml")
				}
				if len(cfg.Targets) != 1 {
					t.Fatalf("len(Targets) = %d, want 1", len(cfg.Targets))
				}
				if cfg.Targets[0].Repo != "python-template-base" {
					t.Errorf("Targets[0].Repo = %q", cfg.Targets[0].Repo)
				}
				if cfg.PR.TitlePrefix != "chore: sync security-base" {
					t.Errorf("PR.TitlePrefix = %q", cfg.PR.TitlePrefix)
				}
			},
		},
		{
			name:    "empty config",
			content: ``,
			wantErr: true,
		},
		{
			name: "missing source",
			content: `files:
  - src: a.yml
    dst: a.yml
targets:
  - owner: o
    repo: r
    branch_prefix: sync/sb
`,
			wantErr: true,
		},
		{
			name: "missing targets",
			content: `source:
  owner: y-maeda1116
  repo: security-base
  branch: main
files:
  - src: a.yml
    dst: a.yml
`,
			wantErr: true,
		},
		{
			name: "missing files",
			content: `source:
  owner: y-maeda1116
  repo: security-base
  branch: main
targets:
  - owner: o
    repo: r
    branch_prefix: sync/sb
`,
			wantErr: true,
		},
		{
			name: "multiple files and targets",
			content: `source:
  owner: y-maeda1116
  repo: security-base
  branch: main
files:
  - src: a.yml
    dst: a.yml
  - src: b.yml
    dst: b.yml
targets:
  - owner: y-maeda1116
    repo: repo-a
    branch_prefix: sync/sb
  - owner: y-maeda1116
    repo: repo-b
    branch_prefix: sync/sb
pr:
  title_prefix: "sync"
`,
			wantErr: false,
			check: func(t *testing.T, cfg *Config) {
				if len(cfg.Files) != 2 {
					t.Errorf("len(Files) = %d, want 2", len(cfg.Files))
				}
				if len(cfg.Targets) != 2 {
					t.Errorf("len(Targets) = %d, want 2", len(cfg.Targets))
				}
			},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			dir := t.TempDir()
			path := filepath.Join(dir, "config.yaml")
			if err := os.WriteFile(path, []byte(tt.content), 0644); err != nil {
				t.Fatalf("write config: %v", err)
			}

			cfg, err := LoadConfig(path)
			if (err != nil) != tt.wantErr {
				t.Errorf("LoadConfig() error = %v, wantErr %v", err, tt.wantErr)
				return
			}
			if err == nil && tt.check != nil {
				tt.check(t, cfg)
			}
		})
	}
}

func TestLoadConfigFileNotFound(t *testing.T) {
	_, err := LoadConfig("/nonexistent/config.yaml")
	if err == nil {
		t.Error("LoadConfig() should return error for missing file")
	}
}

func TestConfigDefaults(t *testing.T) {
	dir := t.TempDir()
	content := `source:
  owner: y-maeda1116
  repo: security-base
  branch: main
files:
  - src: a.yml
    dst: a.yml
targets:
  - owner: o
    repo: r
    branch_prefix: sync/sb
`
	path := filepath.Join(dir, "config.yaml")
	if err := os.WriteFile(path, []byte(content), 0644); err != nil {
		t.Fatalf("write config: %v", err)
	}

	cfg, err := LoadConfig(path)
	if err != nil {
		t.Fatalf("LoadConfig() error = %v", err)
	}

	// PR section has default title_prefix
	if cfg.PR.TitlePrefix != "" {
		t.Errorf("PR.TitlePrefix = %q, want empty (not set)", cfg.PR.TitlePrefix)
	}
}

func TestConfigValidateDeleteAndExclude(t *testing.T) {
	base := func() Config {
		return Config{
			Source:  Source{Owner: "o", Repo: "r", Branch: "main"},
			Files:   []FileMapping{{Src: "a.yml", Dst: "a.yml"}, {Src: "b.yml", Dst: "b.yml"}},
			Targets: []Target{{Owner: "o", Repo: "t", BranchPrefix: "sync/x"}},
		}
	}

	tests := []struct {
		name    string
		mutate  func(c *Config)
		wantErr string
	}{
		{"valid delete and exclude", func(c *Config) {
			c.Delete = []string{"configs/old.json"}
			c.Targets[0].Exclude = []string{"b.yml"}
		}, ""},
		{"delete escapes repo", func(c *Config) { c.Delete = []string{"../x"} }, "must stay inside"},
		{"delete absolute", func(c *Config) { c.Delete = []string{"/etc/passwd"} }, "relative path"},
		{"delete empty", func(c *Config) { c.Delete = []string{""} }, "path is required"},
		{"delete conflicts with sync", func(c *Config) { c.Delete = []string{"a.yml"} }, "also a sync destination"},
		{"exclude unknown dst", func(c *Config) { c.Targets[0].Exclude = []string{"typo.yml"} }, "not a sync destination"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			cfg := base()
			tt.mutate(&cfg)
			err := cfg.validate()
			if tt.wantErr == "" {
				if err != nil {
					t.Fatalf("unexpected error: %v", err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tt.wantErr) {
				t.Fatalf("error = %v, want containing %q", err, tt.wantErr)
			}
		})
	}
}

// 同梱の config.yaml が検証を通ること (誤記のまま main に入るのを防ぐ)。
func TestBundledConfigIsValid(t *testing.T) {
	if _, err := LoadConfig("config.yaml"); err != nil {
		t.Fatalf("config.yaml: %v", err)
	}
}

// src・dst が外を指すと、空実行でも clone の外のファイルを読み書きしてしまう。
func TestConfigValidateFilePathsStayInsideRepository(t *testing.T) {
	tests := []struct {
		name    string
		src     string
		dst     string
		wantErr bool
	}{
		{"nested path", ".github/workflows/a.yml", "configs/a.yml", false},
		{"dst is not in clean form", "a.yml", "a/../b.yml", true},
		{"src is not in clean form", "./a.yml", "a.yml", true},
		{"trailing slash", "a.yml", "b.yml/", true},
		{"name starting with dots", "..a.yml", "..a.yml", false},
		{"dst escapes", "a.yml", "../a.yml", true},
		{"dst escapes after cleaning", "a.yml", "a/../../b.yml", true},
		{"dst is absolute", "a.yml", "/tmp/a.yml", true},
		{"dst is the repository itself", "a.yml", ".", true},
		{"src escapes", "../a.yml", "a.yml", true},
		{"src is absolute", "/etc/hostname", "a.yml", true},
		{"dst is in .git", "a.yml", ".git/config", true},
		{"dst is .git itself", "a.yml", ".git", true},
		{"dst is in .git with another case", "a.yml", ".GIT/hooks/pre-commit", true},
		{"src is in .git", ".git/config", "a.yml", true},
		{"names that only start with .git", ".gitignore", ".github/CODEOWNERS", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			cfg := Config{
				Source:  Source{Owner: "o", Repo: "r", Branch: "main"},
				Files:   []FileMapping{{Src: tt.src, Dst: tt.dst}},
				Targets: []Target{{Owner: "o", Repo: "t", BranchPrefix: "p"}},
			}
			if err := cfg.validate(); (err != nil) != tt.wantErr {
				t.Errorf("validate() with src %q, dst %q = %v, wantErr %v", tt.src, tt.dst, err, tt.wantErr)
			}
		})
	}
}
