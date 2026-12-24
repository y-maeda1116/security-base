package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func dryRunSyncer(t *testing.T, git GitOps) *Syncer {
	t.Helper()
	srcDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(srcDir, "a.yml"), []byte("content"), 0600); err != nil {
		t.Fatal(err)
	}
	// GitHub クライアントは nil。dry-run が API を呼べば panic でテストが落ちる
	syncer := NewSyncer(git, nil, &Config{
		Source:  Source{Owner: "o", Repo: "src", Branch: "main"},
		Files:   []FileMapping{{Src: "a.yml", Dst: "a.yml"}},
		Targets: []Target{{Owner: "o", Repo: "tgt", BranchPrefix: "sync/sb"}},
		PR:      PRConfig{TitlePrefix: "chore: sync"},
	}, srcDir)
	syncer.dryRun = true
	return syncer
}

func TestDryRun_NeverWritesToTarget(t *testing.T) {
	tests := []struct {
		name        string
		git         *stubGitOps
		wantSkipped bool
		wantDiff    string
		wantErr     bool
	}{
		{name: "changes", git: &stubGitOps{sha: "abc", hasChanges: true, diff: "+content"}, wantDiff: "+content"},
		{name: "no changes", git: &stubGitOps{sha: "abc"}, wantSkipped: true},
		{name: "diff fails", git: &stubGitOps{sha: "abc", hasChanges: true, diffErr: errors.New("boom")}, wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			r := dryRunSyncer(t, tt.git).SyncAll(context.Background())[0]
			if (r.Error != nil) != tt.wantErr {
				t.Fatalf("Error = %v, wantErr %v", r.Error, tt.wantErr)
			}
			if r.Skipped != tt.wantSkipped || r.Diff != tt.wantDiff {
				t.Errorf("Skipped = %v, Diff = %q; want %v, %q", r.Skipped, r.Diff, tt.wantSkipped, tt.wantDiff)
			}
			for _, call := range tt.git.calls {
				if strings.HasPrefix(call, "Commit:") || strings.HasPrefix(call, "Push:") {
					t.Errorf("dry-run must not call %s", call)
				}
			}
		})
	}
}

// 本物の git で、新規・変更・削除のどれも差分に出ることを確かめる。
func TestGitClient_DiffShowsAddedModifiedDeleted(t *testing.T) {
	dir := t.TempDir()
	git := func(args ...string) {
		t.Helper()
		args = append([]string{"-C", dir, "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"}, args...)
		if out, err := (&realRunner{}).Run("git", args...); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	write := func(name, body string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0600); err != nil {
			t.Fatal(err)
		}
	}
	git("init", "-q")
	write("mod.txt", "old\n")
	write("del.txt", "gone\n")
	git("add", "-A")
	git("commit", "-q", "-m", "init")

	write("mod.txt", "new\n")
	write("add.txt", "added\n")
	if err := os.Remove(filepath.Join(dir, "del.txt")); err != nil {
		t.Fatal(err)
	}

	client := NewGitClient()
	if changed, err := client.HasChanges(dir); err != nil || !changed {
		t.Fatalf("HasChanges() = %v, %v; want true, nil", changed, err)
	}
	diff, err := client.Diff(dir)
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{"-old", "+new", "+added", "-gone"} {
		if !strings.Contains(diff, want) {
			t.Errorf("diff missing %q:\n%s", want, diff)
		}
	}
}

func TestValidateFlags(t *testing.T) {
	tests := []struct {
		name    string
		dryRun  bool
		srcDir  string
		wantErr bool
	}{
		{"normal run", false, "", false},
		{"dry-run from the source branch", true, "", false},
		{"dry-run from a local checkout", true, "../..", false},
		{"local checkout without dry-run", false, "../..", true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if err := validateFlags(tt.dryRun, tt.srcDir); (err != nil) != tt.wantErr {
				t.Errorf("validateFlags(%v, %q) = %v, wantErr %v", tt.dryRun, tt.srcDir, err, tt.wantErr)
			}
		})
	}
}
