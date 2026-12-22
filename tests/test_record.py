"""cartshelf/record.py (4b, manager 2026-12-03): the start-up classes are plain records, not dataclasses (dataclasses compiles
their methods with exec() at every import: ~21x the PC's cost on the SP). Each record must behave exactly as the dataclass
it was: every converted class is checked against a dataclass twin made from the same annotations and defaults."""
import dataclasses
import importlib
import os
import subprocess
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import record  # noqa: E402
from cartshelf.record import field  # noqa: E402

# The converted classes (4b): each one has a dataclass twin below. A new record anywhere in cartshelf must be added here.
CONVERTED = {
    "cartshelf.config": ("Config",), "cartshelf.theme": ("Theme",), "cartshelf.profiles": ("Profile",),
    "cartshelf.state": ("State",), "cartshelf.systems": ("System",), "cartshelf.app": ("Shelf",),
    "cartshelf.library": ("Game", "LinkGame"), "cartshelf.time_chip": ("Chip",), "cartshelf.wake": ("Waking",),
    "cartshelf.sort_shuffle": ("Shuffle",), "cartshelf.studio_move": ("Move",), "cartshelf.lamp": ("Lamp",),
    "cartshelf.anim": ("Fx",), "cartshelf.star_sticker": ("Peel",), "cartshelf.game_places": ("Places",),
    "cartshelf.motion": ("Timed", "ToastIn", "Dots", "Roll", "Glide", "Step", "Paint"),
    "cartshelf.desk": ("Placement",), "cartshelf.jump_tab": ("Tab",), "cartshelf.bin_drop": ("Drop",),
    "cartshelf.seal_stamp": ("Stamp",), "cartshelf.menus": ("Item", "Menu"), "cartshelf.handoff": ("Hold",),
    "cartshelf.screensaver": ("Art", "Slide", "Frame"), "cartshelf.boot_look": ("Place",), "cartshelf.logo_shelf": ("Opening",),
    "cartshelf.pc.demo_games": ("DemoGame",), "cartshelf.romdelete": ("File", "Plan", "Entry"), "cartshelf.switcher": ("Entry",),
    "cartshelf.scraper": ("RomInfo", "Progress"), "cartshelf.accounts": ("Accounts",),
    "cartshelf.launch_options": ("Option", "Declaration"),
}
FROZEN = {"profiles.Profile", "systems.System", "screensaver.Art", "screensaver.Slide", "screensaver.Frame", "boot_look.Place",
          "romdelete.File"}


def frozen_of(cls) -> bool:
    return f"{cls.__module__.rsplit('.', 1)[-1]}.{cls.__name__}" in FROZEN
SAMPLE = {"Shelf": {"games": [], "id": "all"}}          # __post_init__ reads its games and id


def converted():
    for mod, names in CONVERTED.items():
        m = importlib.import_module(mod)
        for name in names:
            yield getattr(m, name)


def _dc_field(f):
    kw = {"repr": f.repr, "compare": f.compare}
    if f.default is not record.MISSING:
        kw["default"] = f.default
    if f.default_factory is not record.MISSING:
        kw["default_factory"] = f.default_factory
    return dataclasses.field(**kw)


def pure_twin(cls, frozen, made=None):
    """A dataclass made from the class's own annotations (and its record bases' twins): dataclasses decides the field order."""
    made = {} if made is None else made
    if cls in made:
        return made[cls]
    bases = tuple(pure_twin(b, frozen, made) for b in cls.__bases__ if record.is_record(b)) or (object,)
    own = cls.__dict__.get("__annotations__", {})
    by_name = {f.name: f for f in record.fields(cls)}
    ns = {"__annotations__": dict(own)}
    for name in own:
        ns[name] = _dc_field(by_name[name])
    twin = dataclasses.dataclass(frozen=frozen)(type(cls.__name__, bases, ns))
    made[cls] = twin
    return twin


def method_twin(cls, frozen):
    """A dataclass subclass of the class itself (its methods, __post_init__ included) with every field: dataclasses' own
    __init__ / __repr__ / __eq__ / __hash__ / __setattr__ on top."""
    fs = record.fields(cls)
    ns = {"__annotations__": {f.name: object for f in fs}, "__qualname__": cls.__qualname__}
    for f in fs:
        ns[f.name] = _dc_field(f)
    return dataclasses.dataclass(frozen=frozen)(type(cls.__name__, (cls,), ns))


def sample(cls):
    """A value for every field: a unique object each (SAMPLE where the class reads one)."""
    return {f.name: SAMPLE.get(cls.__name__, {}).get(f.name, _Token(f"{cls.__name__}.{f.name}")) for f in record.fields(cls)}


class _Token:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"<{self.name}>"


class EveryConvertedClass(unittest.TestCase):
    def test_none_of_the_start_up_classes_is_a_dataclass_any_more(self):
        """A whole start (App() and its first frame) in a Python of its own, so only what start-up imports is looked at."""
        code = ("import dataclasses, sys, tempfile\n"
                "from pathlib import Path\n"
                "from unittest import mock\n"
                "from cartshelf import app as app_mod\n"
                "from cartshelf.config import load_config\n"
                "tmp = Path(tempfile.mkdtemp())\n"
                "(tmp / 'roms' / 'gb').mkdir(parents=True)\n"
                "(tmp / 'roms' / 'gb' / 'A.gb').write_bytes(b'x')\n"
                "cfg = load_config(str(tmp / 'roms'), str(tmp / 'data'), dry_run=True, windowed=True)\n"
                "with mock.patch.object(app_mod, 'on_device', return_value=False):\n"
                "    a = app_mod.App(cfg, headless=False)\n"
                "    a.render()\n"
                "a.renderer.art.stop(10.0)\n"
                "import pygame, shutil; pygame.quit(); shutil.rmtree(tmp, ignore_errors=True)\n"
                "print(sorted(f'{m}.{n}' for m, mod in list(sys.modules.items()) if m.startswith('cartshelf')\n"
                "             for n, o in vars(mod).items() if isinstance(o, type) and o.__module__ == m and dataclasses.is_dataclass(o)))\n")
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1", CARTSHELF_DEV_NOLOG="1")
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "[]",
                         "a dataclass on the start path costs an exec() per method at every start (4b): use cartshelf.record")

    def test_every_record_in_cartshelf_is_checked_here(self):
        listed = {f"{m}.{n}" for m, names in CONVERTED.items() for n in names}
        list(converted())
        found = set()
        for m, mod in list(sys.modules.items()):
            if m.startswith("cartshelf"):
                for name, obj in vars(mod).items():
                    if isinstance(obj, type) and obj.__module__ == m and "__record_fields__" in obj.__dict__:
                        found.add(f"{m}.{name}")
        self.assertEqual(sorted(found - listed), [])

    def test_the_same_fields_order_and_defaults_as_a_dataclass(self):
        for cls in converted():
            with self.subTest(cls=cls.__qualname__):
                twin = pure_twin(cls, frozen_of(cls))
                mine, theirs = record.fields(cls), dataclasses.fields(twin)
                self.assertEqual([f.name for f in mine], [f.name for f in theirs])
                for a, b in zip(mine, theirs):
                    self.assertEqual(a.default is record.MISSING, b.default is dataclasses.MISSING, a.name)
                    if a.default is not record.MISSING:
                        self.assertEqual(a.default, b.default, a.name)
                    self.assertIs(a.default_factory if a.default_factory is not record.MISSING else None,
                                  b.default_factory if b.default_factory is not dataclasses.MISSING else None, a.name)
                    self.assertEqual((a.repr, a.compare), (b.repr, b.compare), a.name)
                for f in theirs:                       # the class keeps plain defaults only, as dataclasses leaves them
                    self.assertEqual(f.name in cls.__dict__ or any(f.name in b.__dict__ for b in cls.__mro__[1:]),
                                     hasattr(twin, f.name), f.name)

    def test_init_repr_eq_hash_and_frozen_as_a_dataclass(self):
        for cls in converted():
            frozen = frozen_of(cls)
            with self.subTest(cls=cls.__qualname__):
                twin = method_twin(cls, frozen)
                vals = sample(cls)
                names = [f.name for f in record.fields(cls)]
                required = [f.name for f in record.fields(cls) if f.default is record.MISSING and f.default_factory is record.MISSING]
                by_kw, twin_kw = cls(**vals), twin(**vals)
                by_pos = cls(*[vals[n] for n in names])
                minimal = {n: vals[n] for n in required}
                least, twin_least = cls(**minimal), twin(**minimal)
                same = self.assertEqual if hasattr(cls, "__post_init__") else self.assertIs    # (Shelf's makes its medias anew)
                for n in names:
                    same(getattr(by_kw, n), getattr(twin_kw, n), n)
                    same(getattr(by_pos, n), getattr(by_kw, n), n)
                    a, b = getattr(least, n), getattr(twin_least, n)
                    self.assertEqual(a, b, n)
                    if n not in required and isinstance(a, (list, dict, set)):
                        self.assertIsNot(a, getattr(cls(**minimal), n), f"{n}: a new one from its default_factory each time")
                self.assertEqual(repr(by_kw), repr(twin_kw))
                self.assertTrue(by_kw == cls(**vals))
                self.assertFalse(by_kw != cls(**vals))
                self.assertFalse(by_kw == twin_kw)                         # another class: NotImplemented both ways
                for n in names:
                    other = dict(vals, **{n: _Token("other")})
                    if cls.__name__ in SAMPLE and n in SAMPLE[cls.__name__]:
                        continue
                    self.assertEqual(cls(**vals) == cls(**other), twin(**vals) == twin(**other), n)
                if frozen:
                    self.assertEqual(hash(by_kw), hash(twin_kw))
                    for n in names:
                        with self.assertRaises(AttributeError):
                            setattr(by_kw, n, 1)
                        with self.assertRaises(AttributeError):
                            delattr(by_kw, n)
                else:
                    self.assertIsNone(cls.__hash__)
                    with self.assertRaises(TypeError):
                        hash(by_kw)
                    setattr(by_kw, names[-1], 5)
                    self.assertEqual(getattr(by_kw, names[-1]), 5)
                with self.assertRaises(TypeError):                         # too many positional
                    cls(*[vals[n] for n in names], 1)
                with self.assertRaises(TypeError):
                    cls(**vals, not_a_field=1)
                if required:
                    with self.assertRaises(TypeError):
                        cls(**{n: v for n, v in minimal.items() if n != required[0]})
                    with self.assertRaises(TypeError):
                        cls(vals[required[0]], **{required[0]: vals[required[0]]}, **{n: vals[n] for n in required[1:]})

    def test_asdict_and_replace_as_a_dataclass(self):
        for cls in converted():
            frozen = frozen_of(cls)
            with self.subTest(cls=cls.__qualname__):
                twin = method_twin(cls, frozen)
                vals = {f.name: ([1, {"a": (2, 3)}] if f.name not in SAMPLE.get(cls.__name__, {}) else SAMPLE[cls.__name__][f.name])
                        for f in record.fields(cls)}
                mine, theirs = record.asdict(cls(**vals)), dataclasses.asdict(twin(**vals))
                self.assertEqual(mine, theirs)
                first = record.fields(cls)[0].name
                r = record.replace(cls(**vals), **{first: "x"})
                self.assertIs(type(r), cls)
                self.assertEqual(getattr(r, first), "x")
                self.assertEqual(record.asdict(r), dataclasses.asdict(dataclasses.replace(twin(**vals), **{first: "x"})))


class RecordItself(unittest.TestCase):
    def test_what_dataclasses_refuses_is_refused(self):
        with self.assertRaises(ValueError):
            @record.record
            class A:
                x: list = []
        with self.assertRaises(TypeError):
            @record.record
            class B:
                x: int = 1
                y: int
        with self.assertRaises(ValueError):
            field(default=1, default_factory=list)

    def test_a_class_attribute_without_an_annotation_is_no_field(self):
        @record.record
        class C:
            a: int
            b = "plain"
        self.assertEqual([f.name for f in record.fields(C)], ["a"])
        self.assertEqual(C(1).b, "plain")
        self.assertEqual(repr(C(1)), "RecordItself.test_a_class_attribute_without_an_annotation_is_no_field.<locals>.C(a=1)")

    def test_a_subclass_redefines_a_field_in_its_place_and_post_init_runs(self):
        seen = []

        @record.record
        class Base:
            a: int
            b: int = 2

        @record.record
        class Sub(Base):
            c: int = 3
            a: int = 1

            def __post_init__(self):
                seen.append((self.a, self.b, self.c))

        self.assertEqual([f.name for f in record.fields(Sub)], ["a", "b", "c"])
        Sub()
        record.replace(Sub(), c=9)
        self.assertEqual(seen, [(1, 2, 3), (1, 2, 3), (1, 2, 9)])

    def test_own_methods_win(self):
        @record.record
        class D:
            a: int

            def __repr__(self):
                return "mine"

            def __eq__(self, other):
                return True
        self.assertEqual(repr(D(1)), "mine")
        self.assertTrue(D(1) == 3)
        self.assertIsNone(D.__hash__)

    def test_a_record_inside_itself_repr_is_cut(self):
        @record.record
        class N:
            nxt: object = None
        n = N()
        n.nxt = n
        self.assertEqual(repr(n), f"{N.__qualname__}(nxt=...)")

    def test_asdict_copies_deep(self):
        @record.record
        class In:
            v: list = field(default_factory=list)

        @record.record
        class Out:
            inner: object
            more: dict = field(default_factory=dict)
        o = Out(In([1, [2]]), {"k": [3]})
        d = record.asdict(o)
        self.assertEqual(d, {"inner": {"v": [1, [2]]}, "more": {"k": [3]}})
        d["inner"]["v"][1].append(9)
        d["more"]["k"].append(9)
        self.assertEqual(o.inner.v, [1, [2]])
        self.assertEqual(o.more, {"k": [3]})

    def test_helpers_refuse_what_is_no_record(self):
        for call in (lambda: record.fields(object()), lambda: record.asdict(object()), lambda: record.replace(object()),
                     lambda: record.asdict(Path)):
            with self.assertRaises(TypeError):
                call()
        self.assertFalse(record.is_record(object()))

    def test_frozen_error_is_an_attribute_error(self):
        @record.record(frozen=True)
        class F:
            a: int
        f = F(1)
        with self.assertRaises(record.FrozenError):
            f.a = 2
        self.assertTrue(issubclass(record.FrozenError, AttributeError))
        self.assertEqual({F(1): "x"}[F(1)], "x")
        f.__dict__["_base"] = 0                        # (shapes.system_in keeps its base beside the fields this way)
        self.assertEqual(f, F(1))


if __name__ == "__main__":
    unittest.main()
