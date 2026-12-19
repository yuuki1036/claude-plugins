# CLAUDE.md

## エラーハンドリング規約

- 全 server action は `withActionErrorHandler` で包む（**無条件**）。
- action 内での独自 try/catch によるエラー変換は禁止。
