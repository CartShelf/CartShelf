"""Plain record classes for start-up: what @dataclass gave them, built without exec() (4b, manager 2026-12-03).

dataclasses writes each class's __init__ / __repr__ / __eq__ (and a frozen class's __setattr__ / __delattr__ / __hash__) as
source text and compiles it with exec() at EVERY import: the .pyc can't keep them. On the SP's H700 that compiling was
most of the self-time of config (37 ms), motion (36), menus (27), theme (20), library (18) ... at every start, after a game
too (sp_timing 2026-12-03; ~21x the PC's cost). Here the same methods are plain closures over the field list: no source,
no compiling.

`@record` / `@record(frozen=True)` and `field(...)` take what the start-up classes used of dataclasses: annotated fields in
order (a base record's first, a redefined one keeps its place), plain defaults, default_factory, repr=False, compare=False,
__post_init__, and a class's own __init__ / __repr__ / __eq__ win. A class attribute without an annotation is no field
(library.Game.sort_name). `fields`, `asdict` and `replace` stand in for dataclasses' own. tests/test_record.py checks every
converted class against its dataclass twin: the same fields, defaults, __init__ errors, repr, ==, hash and frozenness.
"""
import copy
from _thread import get_ident as _thread_id

__all__ = ["record", "field", "fields", "asdict", "replace", "is_record", "FrozenError", "MISSING"]


class _Missing:
    __slots__ = ()

    def __repr__(self):
        return "MISSING"


MISSING = _Missing()


class FrozenError(AttributeError):
    """A field of a frozen record was set or deleted (dataclasses' FrozenInstanceError, an AttributeError too)."""


class Field:
    __slots__ = ("name", "default", "default_factory", "repr", "compare")

    def __init__(self, default=MISSING, default_factory=MISSING, repr=True, compare=True):
        if default is not MISSING and default_factory is not MISSING:
            raise ValueError("cannot specify both default and default_factory")
        self.name = None
        self.default = default
        self.default_factory = default_factory
        self.repr = repr
        self.compare = compare

    def __repr__(self):
        return f"Field(name={self.name!r}, default={self.default!r}, default_factory={self.default_factory!r})"


def field(*, default=MISSING, default_factory=MISSING, repr=True, compare=True):
    return Field(default, default_factory, repr, compare)


_FIELDS = "__record_fields__"


def is_record(obj) -> bool:
    cls = obj if isinstance(obj, type) else type(obj)
    return _FIELDS in cls.__dict__ or any(_FIELDS in c.__dict__ for c in cls.__mro__[1:])


def fields(class_or_instance) -> tuple:
    """The record's fields in order (each with .name, .default, .default_factory), as dataclasses.fields."""
    try:
        return tuple(getattr(class_or_instance, _FIELDS).values())
    except AttributeError:
        raise TypeError("must be called with a record type or instance") from None


def asdict(obj) -> dict:
    """dataclasses.asdict: nested records, lists, tuples and dicts copied through, everything else deep-copied."""
    if isinstance(obj, type) or not is_record(obj):
        raise TypeError("asdict() should be called on record instances")
    return _asdict(obj)


def _asdict(v):
    if not isinstance(v, type) and hasattr(type(v), _FIELDS):
        return {f.name: _asdict(getattr(v, f.name)) for f in getattr(v, _FIELDS).values()}
    if isinstance(v, tuple) and hasattr(v, "_fields"):           # a namedtuple: built from its parts
        return type(v)(*[_asdict(x) for x in v])
    if isinstance(v, (list, tuple)):
        return type(v)(_asdict(x) for x in v)
    if isinstance(v, dict):
        return type(v)((_asdict(k), _asdict(x)) for k, x in v.items())
    return copy.deepcopy(v)


def replace(obj, **changes):
    """dataclasses.replace: a new record of the same class, these fields changed (through __init__, so __post_init__ runs)."""
    if isinstance(obj, type) or not is_record(obj):
        raise TypeError("replace() should be called on record instances")
    for f in getattr(obj, _FIELDS).values():
        if f.name not in changes:
            changes[f.name] = getattr(obj, f.name)
    return obj.__class__(**changes)


def record(cls=None, /, *, frozen=False):
    """@record or @record(frozen=True): see the module's docstring."""
    def wrap(c):
        return _process(c, frozen)
    return wrap if cls is None else wrap(cls)


def _process(cls, frozen):
    fields_ = {}
    for base in cls.__mro__[-1:0:-1]:                             # base records' fields first, the farthest base first
        got = base.__dict__.get(_FIELDS)
        if got:
            fields_.update(got)
    own = cls.__dict__.get("__annotations__")
    if own is None:                                               # (Python 3.14 keeps them behind __annotate__)
        own = getattr(cls, "__annotations__", {}) if "__annotate__" in cls.__dict__ else {}
    for name in own:
        value = cls.__dict__.get(name, MISSING)
        f = value if isinstance(value, Field) else Field(default=value)
        f.name = name
        fields_[name] = f
        if isinstance(value, Field):                              # as dataclasses: the class keeps the plain default only
            if f.default is MISSING:
                delattr(cls, name)
            else:
                setattr(cls, name, f.default)
    for name, f in fields_.items():
        if isinstance(f.default, (list, dict, set)):
            raise ValueError(f"mutable default {type(f.default)} for field {name} is not allowed: use default_factory")
    seen_default = None
    for name, f in fields_.items():
        has = f.default is not MISSING or f.default_factory is not MISSING
        if has:
            seen_default = name
        elif seen_default is not None:
            raise TypeError(f"non-default argument {name!r} follows default argument {seen_default!r}")
    setattr(cls, _FIELDS, fields_)
    own_dict = cls.__dict__
    if "__init__" not in own_dict:
        cls.__init__ = _make_init(cls, fields_, frozen)
    if "__repr__" not in own_dict:
        cls.__repr__ = _make_repr(fields_)
    if "__eq__" not in own_dict:
        cls.__eq__ = _make_eq(fields_)
    if frozen:
        for name in ("__setattr__", "__delattr__"):
            if name in own_dict:
                raise TypeError(f"cannot overwrite attribute {name} in class {cls.__name__}")
        cls.__setattr__, cls.__delattr__ = _make_frozen(cls, fields_)
    if "__hash__" not in own_dict or own_dict["__hash__"] is None:   # (a class body's own __eq__ sets __hash__ = None)
        if frozen:
            cls.__hash__ = _make_hash(fields_)
        elif "__hash__" not in own_dict:
            cls.__hash__ = None                                    # eq without frozen: unhashable, as dataclasses
    return cls


class _Required:
    __slots__ = ()


class _Factory:
    __slots__ = ()


_REQUIRED, _FACTORY = _Required(), _Factory()


def _make_init(cls, fields_, frozen):
    """One generic __init__ (no exec()). The values are laid out in a copy of the defaults (field order, as dataclasses sets
    them) and put in the instance's __dict__ in one go: library.Game is made thousands of times at start. A subclass that
    isn't a record itself (menus.LiveRow's property fields) gets them one by one through setattr, as dataclasses does."""
    names = tuple(fields_)
    n = len(names)
    known = frozenset(names)
    base = {name: (f.default if f.default is not MISSING else _FACTORY if f.default_factory is not MISSING else _REQUIRED)
            for name, f in fields_.items()}
    factories = tuple((name, f.default_factory) for name, f in fields_.items() if f.default_factory is not MISSING)
    required = tuple(name for name, v in base.items() if v is _REQUIRED)
    post = hasattr(cls, "__post_init__")
    plain = not any(hasattr(type(getattr(cls, name, None)), "__set__") for name in names)   # (no field is a property here)
    qual = cls.__qualname__
    put = object.__setattr__

    def __init__(self, *args, **kw):
        if len(args) > n:
            raise TypeError(f"{qual}.__init__() takes {n + 1} positional arguments but {len(args) + 1} were given")
        values = base.copy()
        values.update(zip(names, args))
        if kw:
            if not known.issuperset(kw):
                name = next(k for k in kw if k not in known)
                raise TypeError(f"{qual}.__init__() got an unexpected keyword argument {name!r}")
            if args and not kw.keys().isdisjoint(names[:len(args)]):
                name = next(k for k in names[:len(args)] if k in kw)
                raise TypeError(f"{qual}.__init__() got multiple values for argument {name!r}")
            values.update(kw)
        for name in required:
            if values[name] is _REQUIRED:
                missing = [nm for nm in required if values[nm] is _REQUIRED]
                raise TypeError(f"{qual}.__init__() missing {len(missing)} required argument"
                                f"{'s' if len(missing) > 1 else ''}: " + ", ".join(repr(m) for m in missing))
        for name, factory in factories:
            if values[name] is _FACTORY:
                values[name] = factory()
        if plain and type(self) is cls:
            self.__dict__.update(values)
        elif frozen:
            for name, value in values.items():
                put(self, name, value)
        else:
            for name, value in values.items():
                setattr(self, name, value)
        if post:
            self.__post_init__()

    __init__.__qualname__ = f"{qual}.__init__"
    return __init__


def _make_repr(fields_):
    shown = tuple(name for name, f in fields_.items() if f.repr)
    busy = set()

    def __repr__(self):
        key = (id(self), _thread_id())
        if key in busy:
            return "..."
        busy.add(key)
        try:
            return f"{self.__class__.__qualname__}(" + ", ".join(f"{n}={getattr(self, n)!r}" for n in shown) + ")"
        finally:
            busy.discard(key)

    return __repr__


def _make_eq(fields_):
    compared = tuple(name for name, f in fields_.items() if f.compare)

    def __eq__(self, other):
        if other.__class__ is self.__class__:
            return tuple(getattr(self, n) for n in compared) == tuple(getattr(other, n) for n in compared)
        return NotImplemented

    return __eq__


def _make_hash(fields_):
    compared = tuple(name for name, f in fields_.items() if f.compare)

    def __hash__(self):
        return hash(tuple(getattr(self, n) for n in compared))

    return __hash__


def _make_frozen(cls, fields_):
    names = frozenset(fields_)

    def __setattr__(self, name, value):
        if type(self) is cls or name in names:
            raise FrozenError(f"cannot assign to field {name!r}")
        super(cls, self).__setattr__(name, value)

    def __delattr__(self, name):
        if type(self) is cls or name in names:
            raise FrozenError(f"cannot delete field {name!r}")
        super(cls, self).__delattr__(name)

    return __setattr__, __delattr__
