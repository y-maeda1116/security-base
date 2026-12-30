# frozen_string_literal: true

# 共通ワークフローの手順を、1 つの Action (composite action) に写す。
#
# 共通ワークフローを呼ぶジョブには continue-on-error を書けず、「落ちるのが正しい」を表せない。
# Action にすれば、手順を書き写さずに、失敗を受け取って確かめられる。
#
#   INPUTS='bandit-target: src' ruby as_action.rb <共通ワークフロー> <Action を置くディレクトリ>
#
# どの手順まで進んだかを $RUNNER_TEMP/last-step に、その手順の run の出力を last-output に残す。
# 最後まで通れば、last-step は "done" になる。
require "fileutils"
require "yaml"

# 写せないもの (env・defaults・if など) が増えたら、黙って落とさずに失敗にする
WORKFLOW_KEYS = ["name", true, "permissions", "jobs"].freeze # true は on (YAML 1.1)
# timeout-minutes は Action に書けないため写さない。見本を動かすジョブ (test-reusable.yml) の制限時間が効く
JOB_KEYS = %w[name runs-on timeout-minutes permissions steps].freeze

def only!(where, hash, allowed)
  extra = hash.keys - allowed
  abort "::error::#{where} に、Action へ写せない項目があります: #{extra.join(', ')}" unless extra.empty?
end

def mark(name)
  { "run" => 'printf %s "$STEP" > "$RUNNER_TEMP/last-step"; : > "$RUNNER_TEMP/last-output"', "shell" => "bash", "env" => { "STEP" => name } }
end

# ワークフローで shell を書かないときと同じ動き (bash -e) で動かし、出力の写しを取る
RUN = <<~'BASH'
  bash -e "$1" 2>&1 | tee "$RUNNER_TEMP/last-output"
  exit "${PIPESTATUS[0]}"
BASH

source, dest = ARGV
# secrets は Action の中では読めない。GITHUB_TOKEN は github.token と同じもの
workflow = YAML.safe_load(File.read(source, encoding: "UTF-8").gsub("secrets.GITHUB_TOKEN", "github.token"))
only!(source, workflow, WORKFLOW_KEYS)
abort "::error::ジョブが 1 つではありません: #{source}" unless workflow["jobs"].size == 1
job = workflow["jobs"].values.first
only!("ジョブ", job, JOB_KEYS)

inputs = workflow[true]["workflow_call"]["inputs"].transform_values { |i| { "default" => i["default"].to_s } }
given = YAML.safe_load(ENV.fetch("INPUTS", "")) || {}
only!("inputs", given, inputs.keys)
given.each { |name, value| inputs[name]["default"] = value.to_s }

steps = job["steps"].flat_map do |step|
  # もう一度 checkout すると、用意した見本が消える
  next [] if step["uses"].to_s.start_with?("actions/checkout@")

  if step["run"]
    abort "::error::shell を指定した手順は写せません: #{step['name']}" if step["shell"]
    step = { "shell" => 'bash ${{ github.action_path }}/run.sh {0}' }.merge(step)
  end
  [mark(step.fetch("name")), step]
end

action = {
  "name" => workflow["name"], "description" => source, "inputs" => inputs,
  "runs" => { "using" => "composite", "steps" => steps + [mark("done")] }
}
FileUtils.mkdir_p(dest)
File.write(File.join(dest, "action.yml"), YAML.dump(action, line_width: -1))
File.write(File.join(dest, "run.sh"), RUN)
