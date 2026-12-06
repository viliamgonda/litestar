# pyright: reportUnnecessaryTypeIgnoreComment=false

from dataclasses import dataclass
from typing import Annotated, Generic, NewType, Optional, TypeAlias, TypeVar

import pytest
from annotated_types import Interval, MinLen
from attr import define
from msgspec import Meta
from typing_extensions import TypeAliasType, TypedDict

from litestar import Litestar, get, post
from litestar._request_parameters.validation import _annotation_for
from litestar.di import NamedDependency, Provide
from litestar.exceptions import ImproperlyConfiguredException
from litestar.params import (
    CookieParameter,
    FromHeader,
    FromPath,
    FromQuery,
    HeaderParameter,
    JSONBody,
    PathParameter,
    QueryParameter,
    SkipValidation,
)
from litestar.status_codes import HTTP_400_BAD_REQUEST
from litestar.testing import create_test_client
from litestar.typing import FieldDefinition


def test_parameter_without_annotation_raises() -> None:
    @get()
    def my_fn(typed: FromQuery[int], untyped) -> None:  # type: ignore[no-untyped-def]
        pass

    with pytest.raises(ImproperlyConfiguredException, match="'untyped' does not have a type annotation"):
        Litestar([my_fn])


def test_dependency_value_is_not_validated() -> None:
    dependencies = {"dep": Provide(lambda: "thirteen", sync_to_thread=False)}
    received: list[object] = []

    @get("/")
    def test(
        dep: NamedDependency[int], param: FromQuery[int], optional_dep: NamedDependency[Optional[int]] = None
    ) -> None:
        received.append(dep)

    with create_test_client(
        route_handlers=[test],
        dependencies=dependencies,
        debug=False,
    ) as client:
        response = client.get("/?param=13")

    assert response.status_code == 200
    assert received == ["thirteen"]


def test_validation_failure_raises_400() -> None:
    dependencies = {"dep": Provide(lambda: 13, sync_to_thread=False)}

    @get("/")
    def test(
        dep: NamedDependency[int], param: FromQuery[int], optional_dep: NamedDependency[Optional[int]] = None
    ) -> None: ...

    with create_test_client(route_handlers=[test], dependencies=dependencies) as client:
        response = client.get("/?param=thirteen")

    assert response.json() == {
        "detail": "Validation failed for GET /?param=thirteen",
        "extra": [{"key": "param", "message": "Expected `int`, got `str`", "source": "query"}],
        "status_code": 400,
    }


def test_invalid_path_parameter() -> None:
    @get("/{param:int}")
    def test(param: Annotated[int, PathParameter(le=10)]) -> None: ...

    with create_test_client(route_handlers=[test]) as client:
        response = client.get("/11")

    assert response.json() == {
        "detail": "Validation failed for GET /11",
        "extra": [{"key": "param", "message": "Expected `int` <= 10", "source": "path"}],
        "status_code": 400,
    }


def test_invalid_marked_parameter_named_like_path_parameter_reports_marked_source() -> None:
    @get("/{param:str}")
    def test(param: FromHeader[int]) -> None: ...

    with create_test_client(route_handlers=[test]) as client:
        response = client.get("/thirteen", headers={"param": "thirteen"})

    assert response.json() == {
        "detail": "Validation failed for GET /thirteen",
        "extra": [{"key": "param", "message": "Expected `int`, got `str`", "source": "header"}],
        "status_code": 400,
    }


def test_validation_error_exception_key() -> None:
    from dataclasses import dataclass

    @dataclass
    class OtherChild:
        val: list[int]

    @dataclass
    class Child:
        val: int
        other_val: int

    @dataclass
    class Parent:
        child: Child
        other_child: OtherChild

    @post("/")
    def handler(data: JSONBody[Parent]) -> None:
        pass

    with create_test_client([handler]) as client:
        response = client.post("/", json={"child": {}, "other_child": {}})

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["extra"][0]["key"] == "child"


def test_invalid_input_attrs() -> None:
    @define
    class OtherChild:
        val: list[int]

    @define
    class Child:
        val: int
        other_val: int

    @define
    class Parent:
        child: Child
        other_child: OtherChild

    @post("/")
    def test(
        data: JSONBody[Parent],
        int_param: FromQuery[int],
        int_header: Annotated[int, HeaderParameter(name="X-SOME-INT")],
        int_cookie: Annotated[int, CookieParameter(name="int-cookie")],
    ) -> None: ...

    with create_test_client(route_handlers=[test]) as client:
        client.cookies.update({"int-cookie": "cookie"})
        response = client.post(
            "/",
            json={"child": {"val": "a", "other_val": "b"}, "other_child": {"val": [1, "c"]}},
            params={"int_param": "param"},
            headers={"X-SOME-INT": "header"},
        )

        assert response.status_code == HTTP_400_BAD_REQUEST

        data = response.json()

        assert data
        assert data["extra"] == [
            {"message": "Expected `int`, got `str`", "key": "child.val", "source": "body"},
            {"message": "Expected `int`, got `str`", "key": "int_param", "source": "query"},
            {"message": "Expected `int`, got `str`", "key": "X-SOME-INT", "source": "header"},
            {"message": "Expected `int`, got `str`", "key": "int-cookie", "source": "cookie"},
        ]


def test_invalid_input_dataclass() -> None:
    @dataclass
    class OtherChild:
        val: list[int]

    @dataclass
    class Child:
        val: int
        other_val: int

    @dataclass
    class Parent:
        child: Child
        other_child: OtherChild

    @post("/")
    def test(
        data: JSONBody[Parent],
        int_param: FromQuery[int],
        length_param: Annotated[str, QueryParameter(min_length=2)],
        int_header: Annotated[int, HeaderParameter(name="X-SOME-INT")],
        int_cookie: Annotated[int, CookieParameter(name="int-cookie")],
    ) -> None: ...

    with create_test_client(route_handlers=[test]) as client:
        client.cookies.update({"int-cookie": "cookie"})
        response = client.post(
            "/",
            json={"child": {"val": "a", "other_val": "b"}, "other_child": {"val": [1, "c"]}},
            params={"int_param": "param", "length_param": "d"},
            headers={"X-SOME-INT": "header"},
        )

        assert response.status_code == HTTP_400_BAD_REQUEST

        data = response.json()

        assert data
        assert data["extra"] == [
            {"message": "Expected `int`, got `str`", "key": "child.val", "source": "body"},
            {"message": "Expected `int`, got `str`", "key": "int_param", "source": "query"},
            {"message": "Expected `str` of length >= 2", "key": "length_param", "source": "query"},
            {"message": "Expected `int`, got `str`", "key": "X-SOME-INT", "source": "header"},
            {"message": "Expected `int`, got `str`", "key": "int-cookie", "source": "cookie"},
        ]


def test_invalid_input_typed_dict() -> None:
    class OtherChild(TypedDict):
        val: list[int]

    class Child(TypedDict):
        val: int
        other_val: int

    class Parent(TypedDict):
        child: Child
        other_child: OtherChild

    @post("/")
    def test(
        data: JSONBody[Parent],
        int_param: FromQuery[int],
        length_param: Annotated[str, QueryParameter(min_length=2)],
        int_header: Annotated[int, HeaderParameter(name="X-SOME-INT")],
        int_cookie: Annotated[int, CookieParameter(name="int-cookie")],
    ) -> None: ...

    with create_test_client(route_handlers=[test]) as client:
        client.cookies.update({"int-cookie": "cookie"})
        response = client.post(
            "/",
            json={"child": {"val": "a", "other_val": "b"}, "other_child": {"val": [1, "c"]}},
            params={"int_param": "param", "length_param": "d"},
            headers={"X-SOME-INT": "header"},
        )

        assert response.status_code == HTTP_400_BAD_REQUEST

        data = response.json()

        assert data
        assert data["extra"] == [
            {"message": "Expected `int`, got `str`", "key": "child.val", "source": "body"},
            {"message": "Expected `int`, got `str`", "key": "int_param", "source": "query"},
            {"message": "Expected `str` of length >= 2", "key": "length_param", "source": "query"},
            {"message": "Expected `int`, got `str`", "key": "X-SOME-INT", "source": "header"},
            {"message": "Expected `int`, got `str`", "key": "int-cookie", "source": "cookie"},
        ]


def test_constraint_violations_of_parameters_reported_together() -> None:
    @get("/")
    def handler(a: Annotated[int, QueryParameter(gt=5)], b: Annotated[int, QueryParameter(lt=5)]) -> None:
        pass

    with create_test_client([handler]) as client:
        response = client.get("/?a=0&b=9")

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["extra"] == [
        {"message": "Expected `int` >= 6", "key": "a", "source": "query"},
        {"message": "Expected `int` <= 4", "key": "b", "source": "query"},
    ]


def test_validate_subscribed_generics() -> None:
    T = TypeVar("T")

    class Foo(Generic[T]):
        def __init__(self, value: str) -> None:
            self.value = value

    @get("/", type_decoders=[(lambda t: t == Foo[str], lambda _, v: Foo(v))])
    async def something(foo: FromQuery[Foo[str]]) -> str:
        return foo.value

    with create_test_client([something]) as client:
        response = client.get("/?foo=x")

    assert response.status_code == 200
    assert response.text == "x"


def test_separate_model_namespace() -> None:
    # https://github.com/litestar-org/litestar/issues/3593

    async def provide_connection() -> str:
        return "connection"

    @get("/connection", dependencies={"connection": provide_connection})
    async def get_connection(connection: NamedDependency[str]) -> str:
        return connection

    async def provide_deserializer() -> str:
        return "deserializer"

    @get("/deserializer", dependencies={"deserializer": provide_deserializer})
    async def get_deserializer(deserializer: NamedDependency[int]) -> str:
        return deserializer  # type: ignore[return-value]

    with create_test_client([get_connection, get_deserializer], raise_server_exceptions=True, debug=True) as client:
        assert client.get("/connection").text == "connection"
        assert client.get("/deserializer").text == "deserializer"


_Bounded: TypeAlias = Annotated[int, Interval(le=10)]
_BoundedAlias = TypeAliasType("_BoundedAlias", Annotated[int, Interval(le=10)])
_BoundedMetaAlias = TypeAliasType("_BoundedMetaAlias", Annotated[int, Meta(le=10)])
_BoundedNewType = NewType("_BoundedNewType", _Bounded)  # pyright: ignore[reportGeneralTypeIssues]
_AliasNewType = NewType("_AliasNewType", _BoundedAlias)  # pyright: ignore[reportGeneralTypeIssues]
_ElemT = TypeVar("_ElemT")
_BoundedBox = TypeAliasType("_BoundedBox", Annotated[list[_ElemT], MinLen(2)], type_params=(_ElemT,))
_RecursiveAlias = TypeAliasType("_RecursiveAlias", "int | list[_RecursiveAlias]")


def test_nested_constraints_enforced_across_type_alias_union_newtype_and_meta() -> None:
    @get("/type-alias")
    async def type_alias(v: FromQuery[_BoundedAlias]) -> int:
        return v

    @get("/optional")
    async def optional(v: FromQuery[_Bounded | None] = None) -> int | None:
        return v

    @get("/newtype")
    async def newtype(v: FromQuery[_BoundedNewType]) -> int:  # pyright: ignore[reportInvalidTypeForm]
        return v

    @get("/alias-newtype")
    async def alias_newtype(v: FromQuery[_AliasNewType]) -> int:
        return v

    @get("/meta")
    async def meta(v: FromQuery[Annotated[int, Meta(le=10)]]) -> int:
        return v

    @get("/meta-alias")
    async def meta_alias(v: FromQuery[_BoundedMetaAlias]) -> int:
        return v

    @get("/union-outer-inner")
    async def union_outer_inner(v: Annotated[_Bounded | None, QueryParameter(ge=1)] = None) -> int | None:
        return v

    @get("/list-bounded")
    async def list_bounded(v: FromQuery[list[_Bounded]]) -> list[int]:
        return v

    @post("/box-bounded")
    async def box_bounded(data: JSONBody[_BoundedBox[_Bounded]]) -> list[int]:
        return data

    @get("/path/{v:int}")
    async def path_param(v: FromPath[_BoundedAlias]) -> int:
        return v

    @get("/header")
    async def header_param(v: FromHeader[_BoundedNewType]) -> int:  # pyright: ignore[reportInvalidTypeForm]
        return v

    with create_test_client(
        [
            type_alias,
            optional,
            newtype,
            alias_newtype,
            meta,
            meta_alias,
            union_outer_inner,
            list_bounded,
            box_bounded,
            path_param,
            header_param,
        ]
    ) as client:
        for path in ("/type-alias", "/optional", "/newtype", "/alias-newtype", "/meta", "/meta-alias", "/list-bounded"):
            assert client.get(f"{path}?v=11").status_code == HTTP_400_BAD_REQUEST
            assert client.get(f"{path}?v=5").status_code == 200

        assert client.get("/optional").status_code == 200
        assert client.get("/union-outer-inner?v=0").status_code == HTTP_400_BAD_REQUEST
        assert client.get("/union-outer-inner?v=11").status_code == HTTP_400_BAD_REQUEST
        assert client.get("/union-outer-inner?v=5").status_code == 200

        assert client.post("/box-bounded", json=[1]).status_code == HTTP_400_BAD_REQUEST
        assert client.post("/box-bounded", json=[1, 11]).status_code == HTTP_400_BAD_REQUEST
        assert client.post("/box-bounded", json=[1, 5]).status_code == 201

        assert client.get("/path/11").status_code == HTTP_400_BAD_REQUEST
        assert client.get("/path/5").status_code == 200

        assert client.get("/header", headers={"v": "11"}).status_code == HTTP_400_BAD_REQUEST
        assert client.get("/header", headers={"v": "5"}).status_code == 200


def test_documentation_only_and_skip_validation_with_nested_constraints() -> None:
    @get("/doc-only")
    async def doc_only(v: Annotated[_BoundedAlias, QueryParameter(ge=5, documentation_only=True)]) -> int:
        return v

    @get("/skip")
    async def skip(v: FromQuery[SkipValidation[_BoundedAlias]]) -> int:
        return v

    with create_test_client([doc_only, skip]) as client:
        # Outer ge=5 is documentation_only, inner alias le=10 is still enforced.
        assert client.get("/doc-only?v=1").status_code == 200
        assert client.get("/doc-only?v=11").status_code == HTTP_400_BAD_REQUEST
        assert client.get("/skip?v=11").status_code == 200


def test_recursive_type_alias_does_not_recurse_infinitely() -> None:
    annotation = _annotation_for(FieldDefinition.from_annotation(FromQuery[_RecursiveAlias]))  # type: ignore[misc]
    assert annotation is not None
