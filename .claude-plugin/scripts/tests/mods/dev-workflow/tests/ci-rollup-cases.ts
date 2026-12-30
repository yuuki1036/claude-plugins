// gh の statusCheckRollup と、期待する判定の組。dev-workflow の PR の信号（pr-signal.test.ts）と、project-hub の
// stopped_checks（test_project_hub_scripts.py の test_ci_judgement_matches_the_pr_signal）の両方がこの組を通す。
// Python の側は `=` より後ろを JSON として読むので、JSON で書けるものだけを置く
export const CI_ROLLUP_CASES: { name: string; ci: string; rollup: Record<string, string>[] }[] = [
  {"name": "全部成功", "ci": "pass", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "StatusContext", "context": "ext/ci", "state": "SUCCESS", "targetUrl": "https://ci.example/s/1"}]},
  {"name": "失敗", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"}]},
  {"name": "時間切れ・起動の失敗・要対応も失敗", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "a", "status": "COMPLETED", "conclusion": "TIMED_OUT", "startedAt": "", "detailsUrl": ""},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "b", "status": "COMPLETED", "conclusion": "STARTUP_FAILURE", "startedAt": "", "detailsUrl": ""},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "c", "status": "COMPLETED", "conclusion": "ACTION_REQUIRED", "startedAt": "", "detailsUrl": ""}]},
  {"name": "commit status の失敗", "ci": "fail", "rollup": [
    {"__typename": "StatusContext", "context": "ext/ci", "state": "ERROR", "targetUrl": "https://ci.example/s/1"}]},
  {"name": "取り消しは失敗と分ける", "ci": "stopped", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "CANCELLED", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"}]},
  {"name": "後の実行が通った取り消し", "ci": "pass", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "CANCELLED", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "後の実行が通った失敗", "ci": "pass", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"}]},
  {"name": "後の実行がまだ始まっていない失敗", "ci": "pending", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "QUEUED", "conclusion": "", "startedAt": "0001-01-01T00:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "前の実行が通っても、後の実行の失敗は残る", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "後の実行が取り消された失敗は残る", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "CANCELLED", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "別の workflow の同名のジョブは置き換えない", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "lint", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "時刻の無い失敗は比べずに残す", "ci": "fail", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T02:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2"}]},
  {"name": "GitHub が打ち切ったチェックは見ない", "ci": "pass", "rollup": [
    {"__typename": "CheckRun", "workflowName": "validate", "name": "a", "status": "COMPLETED", "conclusion": "STALE", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"},
    {"__typename": "CheckRun", "workflowName": "validate", "name": "b", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-12-26T01:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/1/job/2"}]}
]
