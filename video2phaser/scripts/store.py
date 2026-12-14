#!/usr/bin/env python3
# coding: utf-8
"""assets.json 的读和写：几批生成同时在跑、或者跑到一半被掐断，也不丢别人的记录、不留半个文件。

给 gen_image.py、gen_audio.py 用，自己不单独运行：

    book = store.Manifest.load(assets.json 的路径)    # 文件不是合法的 JSON 时抛 ValueError
    book.data 就是清单，照常改它（攥着它的子字典改也行）
    book.save()                                       # 写盘

save() 做三件事：重新读一遍盘上的，和自己的改动按条目合并（自己这次改过的用自己的，没改过的用盘上的——
那是别的批次写的）；先写到临时文件再换上去（写到一半被掐断，原来的文件还是好的）；写的时候上一把锁，
两个过程不会同时写。实测过的失手：两批生成的时间一重叠，后写的把先写的记录整份盖掉，一句台词的 file 字段
丢了，对账不过。
只用 Python 标准库。
"""
import copy
import json
import os
import tempfile
import time
from pathlib import Path

STALE = 120      # 锁文件这么久没更新，算上次没写完就退了，可以拆掉
WAIT = 30        # 最多等别的过程多久，秒


def merge(base, mine, disk):
    """三方合并。base 是自己开工时读到的那份，mine 是自己手里改过的这份，disk 是此刻盘上的那份。"""
    if not (isinstance(mine, dict) and isinstance(base, dict) and isinstance(disk, dict)):
        return mine if mine != base else disk
    out = {}
    for k in list(disk) + [k for k in mine if k not in disk]:
        if k not in mine:
            if k in base:
                continue                    # 自己这次删了它
            out[k] = disk[k]                # 别的批次新加的
        elif k not in disk:
            out[k] = mine[k]                # 自己新加的
        else:
            out[k] = merge(base.get(k), mine[k], disk[k])
    return out


def sync(target, data):
    """把 data 并进 target。原地改：调用者攥着的子字典还是原来那几个对象。"""
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(target.get(k), dict):
            sync(target[k], v)
        else:
            target[k] = v


class Manifest(object):
    def __init__(self, path, data):
        self.path, self.data = Path(path), data
        self.base = copy.deepcopy(data)

    @classmethod
    def load(cls, path):
        """读清单；没有这个文件就当是空的。读不了抛 OSError，不是合法的 JSON 抛 ValueError。"""
        path = Path(path)
        text = path.read_text(encoding="utf-8") if path.exists() else "{}"
        return cls(path, json.loads(text))

    def _lock(self):
        lock = self.path.with_name(self.path.name + ".lock")
        deadline = time.time() + WAIT
        while True:
            try:
                os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return lock
            except FileExistsError:
                try:
                    stale = time.time() - lock.stat().st_mtime > STALE
                except OSError:
                    stale = False
                if stale:
                    try:
                        lock.unlink()
                    except OSError:
                        pass
                    continue
                if time.time() > deadline:
                    raise RuntimeError("等了 %d 秒，%s 还被别的生成过程占着（%s）" % (WAIT, self.path.name, lock))
                time.sleep(0.1)

    def save(self):
        """合并盘上的、原子地写回。返回写下去的那份（它也已经并进 self.data）。"""
        lock = self._lock()
        try:
            try:
                disk = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            except ValueError:
                disk = {}                     # 盘上的是半个文件（写到一半被掐断）：自己这份是全的
            data = merge(self.base, self.data, disk)
            fd, tmp = tempfile.mkstemp(prefix="." + self.path.name + "-", suffix=".tmp", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                    f.write("\n")
                for i in range(20):           # Windows 上别的过程正好在读这个文件时会换不动，稍等再试
                    try:
                        os.replace(tmp, str(self.path))
                        break
                    except PermissionError:
                        if i == 19:
                            raise
                        time.sleep(0.1)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            sync(self.data, data)
            self.base = copy.deepcopy(self.data)
            return data
        finally:
            try:
                lock.unlink()
            except OSError:
                pass
