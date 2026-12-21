# -*- coding: utf-8 -*-
"""调用链解析（--chain 数据源）测试。

真实 AST 解析：同文件下游、self 方法调用、跨文件下游、未解析（stdlib）、
入口未找到、链长度上限。
"""

from pathlib import Path

from trinitycode.core.trinity.call_chain import resolve_call_chain


def _mk_project(tmp: Path) -> Path:
    (tmp / "src").mkdir(parents=True)
    (tmp / "src" / "a.py").write_text(
        "def helper(x):\n    return x + 1\n\n"
        "class Service:\n"
        "    def _internal(self, v):\n"
        "        return v * 2\n\n"
        "def entry(p):\n"
        "    a = helper(p)\n"
        "    s = Service()\n"
        "    b = s._internal(a)\n"
        "    return b\n",
        encoding="utf-8",
    )
    (tmp / "src" / "b.py").write_text(
        "def downstream(q):\n    return q - 1\n", encoding="utf-8",
    )
    # a.py 的 entry 不调 b.py——单独验证跨文件用另一个入口
    (tmp / "src" / "c.py").write_text(
        "def cross_entry(z):\n"
        "    from src.b import downstream\n"
        "    return downstream(z)\n",
        encoding="utf-8",
    )
    return tmp


def test_resolve_same_file_callees(tmp_path: Path):
    """entry 调 helper（Name 调用）+ Service._internal（self 方法）。"""
    _mk_project(tmp_path)
    chain = resolve_call_chain(tmp_path, "src/a.py", "entry")
    assert chain["entry"]["name"] == "entry"
    names = {c["name"] for c in chain["callees"]}
    assert "helper" in names
    assert "_internal" in names  # self.method → Attribute 调用
    for c in chain["callees"]:
        assert c["file"] == "src/a.py"
        assert "def " in c["source"]  # 源码带上了


def test_resolve_cross_file_callee(tmp_path: Path):
    """跨文件下游（c.py 的 cross_entry 调 b.py 的 downstream）。"""
    _mk_project(tmp_path)
    chain = resolve_call_chain(tmp_path, "src/c.py", "cross_entry")
    names = {c["name"] for c in chain["callees"]}
    assert "downstream" in names
    callee = next(c for c in chain["callees"] if c["name"] == "downstream")
    assert callee["file"] == "src/b.py"


def test_resolve_unresolved_calls_listed(tmp_path: Path):
    """stdlib/三方库调用不匹配项目索引——进 unresolved（如实列出，不猜）。"""
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "d.py").write_text(
        "import os\n\n"
        "def uses_stdlib(p):\n"
        "    return os.path.join(p, 'x')\n",
        encoding="utf-8",
    )
    chain = resolve_call_chain(tmp_path, "src/d.py", "uses_stdlib")
    assert chain["callees"] == []
    # os.path.join → Attribute(attr='join')——调用名 'join' 不在索引 → unresolved
    assert "join" in chain["unresolved"]


def test_resolve_entry_not_found(tmp_path: Path):
    _mk_project(tmp_path)
    chain = resolve_call_chain(tmp_path, "src/a.py", "no_such_function")
    assert chain["error"] == "入口函数未找到"
    assert chain["callees"] == []


def test_resolve_self_recursion_excluded(tmp_path: Path):
    """自递归不进链（depth 1 天然截断 + 排除入口自身）。"""
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "e.py").write_text(
        "def recur(n):\n"
        "    if n > 0:\n"
        "        return recur(n - 1)\n"
        "    return 0\n",
        encoding="utf-8",
    )
    chain = resolve_call_chain(tmp_path, "src/e.py", "recur")
    names = [c["name"] for c in chain["callees"]]
    assert "recur" not in names  # 入口自身被排除


def test_resolve_no_callees(tmp_path: Path):
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "f.py").write_text(
        "def isolated(p):\n    return p\n", encoding="utf-8",
    )
    chain = resolve_call_chain(tmp_path, "src/f.py", "isolated")
    assert chain["callees"] == []
    assert chain["unresolved"] == []


def test_resolve_max_callees_cap(tmp_path: Path):
    """链长度上限——注入上下文的体量护栏。"""
    (tmp_path / "src").mkdir(parents=True)
    lines = []
    for i in range(15):
        lines.append(f"def t{i}(x):\n    return x\n")
    lines.append("def big(p):\n")
    for i in range(15):
        lines.append(f"    v{i} = t{i}(p)\n")
    (tmp_path / "src" / "g.py").write_text("\n".join(lines), encoding="utf-8")
    chain = resolve_call_chain(tmp_path, "src/g.py", "big")
    assert len(chain["callees"]) <= 10  # MAX_CALLEES 护栏
