// project-hub の mods の入口（hooks.json の `modules` はプラグインに 1 つだけ）
import type { Register } from 'claude-code'

import { registerHubWatch } from './hub-watch'

export const register: Register = on => {
  registerHubWatch(on)
}
