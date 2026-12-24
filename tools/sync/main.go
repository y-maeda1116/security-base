package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
)

func main() {
	configPath := flag.String("config", "config.yaml", "path to config.yaml")
	dryRun := flag.Bool("dry-run", false, "show the diff for each target without committing, pushing, or creating PRs")
	srcDir := flag.String("src", "", "use a local checkout (including uncommitted changes) as the source; requires -dry-run")
	flag.Parse()

	if err := validateFlags(*dryRun, *srcDir); err != nil {
		log.Fatal(err)
	}

	cfg, err := LoadConfig(*configPath)
	if err != nil {
		log.Fatalf("load config: %v", err)
	}

	ctx := context.Background()

	// dry-run では GitHub API を使わないため、トークンの取得もクライアントの作成もしない。
	var gh GitHubOps
	if !*dryRun {
		token, err := GetToken()
		if err != nil {
			log.Fatalf("get token: %v", err)
		}
		gh = NewGitHubService(ctx, token)
	}

	syncer := NewSyncer(NewGitClient(), gh, cfg, *srcDir)
	syncer.dryRun = *dryRun

	results := syncer.SyncAll(ctx)

	fmt.Println("\n=== Sync Results ===")
	hasError := false
	for _, r := range results {
		if r.Error != nil {
			fmt.Printf("[ERROR] %s/%s: %v\n", r.Target.Owner, r.Target.Repo, r.Error)
			hasError = true
		} else if *dryRun {
			fmt.Print(formatDryRunResult(r))
		} else if r.Skipped {
			fmt.Print(formatSkipped(r))
		} else {
			fmt.Printf("[OK]    %s/%s: %s\n", r.Target.Owner, r.Target.Repo, r.PRURL)
		}
	}

	if hasError {
		os.Exit(1)
	}
}

// validateFlags は、手元の (未マージの) 内容を配布先へ push できる組み合わせを拒否する。
func validateFlags(dryRun bool, srcDir string) error {
	if srcDir != "" && !dryRun {
		return errors.New("-src requires -dry-run: only the configured source branch can be distributed")
	}
	return nil
}

// formatSkipped は、差分が無いことと、前の PR が開いていて届けられないことを分けて伝える。
// 後者は、片付けるまで新しい変更が届かないため、Actions の警告として出す。
func formatSkipped(r TargetResult) string {
	name := r.Target.Owner + "/" + r.Target.Repo
	if r.OpenPR {
		return fmt.Sprintf("::warning::%s: 前の同期 PR が開いているため、今回の変更は確かめず、届けていません。PR を片付けてから Sync Templates を手動実行してください\n", name)
	}
	return fmt.Sprintf("[SKIP]  %s: no changes\n", name)
}

func formatDryRunResult(r TargetResult) string {
	name := r.Target.Owner + "/" + r.Target.Repo
	if r.Skipped {
		return fmt.Sprintf("[DRY-RUN] %s: no changes\n", name)
	}
	return fmt.Sprintf("[DRY-RUN] %s: would create a PR with this diff\n%s\n", name, r.Diff)
}
