// project-hub の mod（hooks/hub-watch.tsx）が $.state に置く値の型の契約

/** 見張りの帯の中身。待っている PR も伝える失敗も無ければ null */
export type WatchBand = {
  /** 待っている PR の件数と、最後に見た時刻 */
  line: string | null
  /** 引けなかった PR・見張りが動かなかったこと */
  warning: string | null
}

declare module 'claude-code' {
  interface PluginState {
    'project-hub': { watchBand: WatchBand | null }
  }
}
