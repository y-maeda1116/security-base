package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"gopkg.in/yaml.v3"
)

type Source struct {
	Owner  string `yaml:"owner"`
	Repo   string `yaml:"repo"`
	Branch string `yaml:"branch"`
}

type FileMapping struct {
	Src string `yaml:"src"`
	Dst string `yaml:"dst"`
}

type Target struct {
	Owner        string `yaml:"owner"`
	Repo         string `yaml:"repo"`
	BranchPrefix string `yaml:"branch_prefix"`
	// Exclude は、この配布先には同期しない dst パス (言語が違い不要なファイルなど)。
	Exclude []string `yaml:"exclude"`
}

type PRConfig struct {
	TitlePrefix  string `yaml:"title_prefix"`
	BodyTemplate string `yaml:"body_template"`
}

type Config struct {
	Source Source        `yaml:"source"`
	Files  []FileMapping `yaml:"files"`
	// Delete は、配布先から削除するパス (同期対象から外した旧ファイル)。
	// 配布先に存在しなければ何もしない。
	Delete  []string `yaml:"delete"`
	Targets []Target `yaml:"targets"`
	PR      PRConfig `yaml:"pr"`
}

func LoadConfig(path string) (*Config, error) {
	// path は運用者が指定する信頼された設定ファイルパス(本ツールの本来用途)のため、
	// 変数からの読み込み (G304) は安全。
	data, err := os.ReadFile(path) //nolint:gosec
	if err != nil {
		return nil, fmt.Errorf("read config: %w", err)
	}

	var cfg Config
	if err := yaml.Unmarshal(data, &cfg); err != nil {
		return nil, fmt.Errorf("parse config: %w", err)
	}

	if err := cfg.validate(); err != nil {
		return nil, err
	}

	return &cfg, nil
}

func (c *Config) validate() error {
	if c.Source.Owner == "" || c.Source.Repo == "" || c.Source.Branch == "" {
		return fmt.Errorf("source owner, repo, and branch are required")
	}
	if len(c.Files) == 0 {
		return fmt.Errorf("at least one file mapping is required")
	}
	for i, f := range c.Files {
		if f.Src == "" || f.Dst == "" {
			return fmt.Errorf("files[%d]: src and dst are required", i)
		}
		// 空実行でも clone へのコピーは行うため、外を指すパスはここで止める
		if err := validateRelPath(f.Src); err != nil {
			return fmt.Errorf("files[%d].src: %w", i, err)
		}
		if err := validateRelPath(f.Dst); err != nil {
			return fmt.Errorf("files[%d].dst: %w", i, err)
		}
	}
	dsts := make(map[string]bool, len(c.Files))
	for _, f := range c.Files {
		dsts[f.Dst] = true
	}
	for i, d := range c.Delete {
		if err := validateRelPath(d); err != nil {
			return fmt.Errorf("delete[%d]: %w", i, err)
		}
		if dsts[d] {
			return fmt.Errorf("delete[%d]: %s is also a sync destination", i, d)
		}
	}
	if len(c.Targets) == 0 {
		return fmt.Errorf("at least one target is required")
	}
	for i, t := range c.Targets {
		if t.Owner == "" || t.Repo == "" || t.BranchPrefix == "" {
			return fmt.Errorf("targets[%d]: owner, repo, and branch_prefix are required", i)
		}
		for j, e := range t.Exclude {
			// 誤記で除外が効かないまま配布されるのを防ぐ
			if !dsts[e] {
				return fmt.Errorf("targets[%d].exclude[%d]: %s is not a sync destination", i, j, e)
			}
		}
	}
	return nil
}

// validateRelPath は、リポジトリの中 (.git を除く) を指す相対パスであることを確かめる。
func validateRelPath(p string) error {
	if p == "" {
		return fmt.Errorf("path is required")
	}
	if filepath.IsAbs(p) || strings.HasPrefix(p, "/") {
		return fmt.Errorf("%s must be a relative path", p)
	}
	clean := filepath.ToSlash(filepath.Clean(p))
	if clean == "." || clean == ".." || strings.HasPrefix(clean, "../") {
		return fmt.Errorf("%s must stay inside the repository", p)
	}
	// clone の git 設定やフックを差し替えると、続く git コマンドの動きが変わる
	if first, _, _ := strings.Cut(clean, "/"); strings.EqualFold(first, ".git") {
		return fmt.Errorf("%s must not be inside .git", p)
	}
	// 検証した形と実際に使う形を同じにする。exclude と dst も文字列で比べている
	if p != clean {
		return fmt.Errorf("%s must be written as %s", p, clean)
	}
	return nil
}
