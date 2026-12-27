"""Step 7 で直した行が、今の作業ツリーの「main との差」に残っているかを決める（GitHub issue #804）.

`prior-fixes.sh push-check` が、記録したブランチと違うブランチからの push で呼ぶ。記録したブランチのコミットを
引き継いだブランチは呼び出し側が先に止めるので、ここで見るのは、引き継ぎが履歴に出ない回（未コミットの修正の
持ち越し・cherry-pick・rebase して改名）と、関係の無いブランチ。

使い方: `fix_carried.py <直す前> <直した後> <今> <記録した時の main> <今取り込んでいる main>`（最初の 3 つは tree）。
stdout に `carried=yes` か `carried=no` を出す。呼び出し側は、出力が無い回（git の失敗など）も `yes` と同じに扱う。
`no` は、直した行がそのままの形では残っていない回。持ち越した先で直した行をすべて書き換えたか、別のファイルへ
移した回も `no` になる。

git の起動は、直したファイルの数によらず 5 回（hook の制限時間の中で終わらせる）。
"""

from __future__ import annotations

import re
import subprocess
import sys

sys.dont_write_bytecode = True    # mutation-ok: 配布物の `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない

#: 英数字も日本語も含まない行（`}` など）は、関係の無い変更どうしでも一致するので手がかりにしない
_WORD_RE = re.compile(rb"[0-9A-Za-z\x80-\xff]")


def _git(*args: str, stdin: bytes = b"") -> bytes:
    return subprocess.run(["git", *args], check=True, input=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL).stdout


def _changed(src: str, dst: str) -> list[bytes]:
    return [p for p in _git("diff", "--no-renames", "--name-only", "-z", src, dst).split(b"\0") if p]


def _renames(src: str, dst: str) -> dict[bytes, bytes]:
    parts = _git("diff", "-M", "--diff-filter=R", "--name-status", "-z", src, dst).split(b"\0")
    return {parts[i + 1]: parts[i + 2] for i in range(0, len(parts) - 2, 3)}


def _line_sets(specs: list[tuple[str, bytes]]) -> dict[tuple[str, bytes], set[bytes]]:
    """(tree, path) ごとの行の集合。字下げだけの違いは同じ行とみなす。path が無ければ空."""
    if any(b"\n" in path for _, path in specs):
        raise ValueError("改行を含むパスは cat-file --batch に渡せない")
    out = _git("cat-file", "--batch", stdin=b"".join(tree.encode() + b":" + path + b"\n" for tree, path in specs))
    sets, pos = {}, 0
    for spec in specs:
        end = out.index(b"\n", pos)
        header, pos = out[pos:end], end + 1
        if header.endswith(b" missing"):
            sets[spec] = set()
            continue
        size = int(header.rsplit(b" ", 1)[1])
        sets[spec] = {line.strip() for line in out[pos:pos + size].splitlines() if _WORD_RE.search(line)}
        pos += size + 1
    return sets


def carried(prev: str, fixed: str, now: str, old_main: str, new_main: str) -> bool:
    renames = _renames(fixed, now)
    pushed = set(_changed(new_main, now))
    # main と同じファイルには、この push に入る修正が無い
    paths = [(path, renames.get(path, path)) for path in _changed(prev, fixed) if renames.get(path, path) in pushed]
    sets = _line_sets([spec for path, here in paths for spec in (
        (prev, path), (fixed, path), (old_main, path), (new_main, here), (now, here))])
    for path, here in paths:
        before, after, old = sets[prev, path], sets[fixed, path], sets[old_main, path]
        main, current = sets[new_main, here], sets[now, here]
        added, removed = after - before - old, (before - after) & old
        if not added and not removed:
            return True    # 手がかりになる行が無い（自分で足した行を消しただけ・main の行を戻しただけなど）
        # 足した行が main に入っていれば、その修正はマージ済み
        if (added - main) & current or (removed & main) - current:
            return True
    return False


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print("usage: fix_carried.py <prev> <fixed> <now> <old-main> <new-main>", file=sys.stderr)
        return 2
    print("carried=" + ("yes" if carried(*argv) else "no"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
