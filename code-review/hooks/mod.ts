// code-review の mods の入口。hooks.json の `modules` はプラグインに 1 つしか書けない（2 つ目は読み込みで拒否）ので、ここで束ねる
import type { Register } from 'claude-code'

import { registerGuideDiff } from './guide-diff'
import { ledgerSpawned, registerLedger } from './review-ledger'
import { registerProgress } from './review-progress'
import { registerRetro } from './review-retro'
import { registerReviewState } from './review-state'

export const register: Register = on => {
  registerGuideDiff(on)
  // 先に登録した hook の行が外側になる。review-progress より外に置かないと、レビューの実行中だけ帯が 1 行に並ばない
  registerReviewState(on)
  registerLedger(on)
  // `agent.spawn` は 1 度しか登録できないので、受ける review-progress から ledger へ渡す
  registerProgress(on, ledgerSpawned)
  registerRetro(on)
}
