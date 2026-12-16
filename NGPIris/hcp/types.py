from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Literal, ReadOnly, TypedDict, TypeIs

from dateutil.tz import tzutc

if TYPE_CHECKING:
    from collections.abc import Callable

    from botocore.response import StreamingBody

    from NGPIris._vendor.types_boto3.types_boto3_s3.literals import (
        ObjectStorageClassType,
    )
    from NGPIris._vendor.types_boto3.types_boto3_s3.type_defs import (
        ObjectTypeDef,
    )

# ruff: noqa: N801


# MQE types -------------------------------------------------


class MQE_ResultSet(TypedDict):
    """
    Typed dictionary for the `ResultSet` dictionaries inside of
    `MQE_QueryResult`.
    """

    changeTimeMilliseconds: str
    changeTimeString: str
    objectPath: str
    operation: str
    size: int


class MQE_Query(TypedDict):
    """
    Typed dictionary for the `Query` dictionary of `MQE_QueryResult`.
    """

    expression: str


class MQE_Status(TypedDict):
    """
    Typed dictionary for the `Status` dictionary of `MQE_QueryResult`.
    """

    code: str
    message: str
    results: int
    totalResults: int


class MQE_QueryResult(TypedDict):
    """
    Typed dictionary for MQE query results.
    """

    query: MQE_Query
    resultSet: list[MQE_ResultSet]
    status: MQE_Status


# POST Request types -------------------------------------------------


class POSTRequestData(TypedDict):
    """
    Super type for all :py:class:`TypedDict` sub types that are POST request
    data.
    """


Unit = Literal["GB", "TB"]


class HardQuotaString(TypedDict):
    """
    Type for modeling the hard quota string.
    """

    size: int
    unit: Unit


class ModifyBucketOptions(POSTRequestData, total=False):
    """
    Type for modeling the POST request data for modifying a bucket.
    """

    description: str
    fullyQualifiedName: str
    hardQuota: HardQuotaString
    name: str  # A namespace cannot be renamed while the Hitachi API for Amazon S3 is enabled.  # noqa: E501
    owner: str
    replicationEnabled: bool
    searchEnabled: bool
    softQuota: int  # Must be between 10 and 95, inclusive.
    id: str
    indexingEnabled: bool


class ModifyBucketOptionsTHQ(POSTRequestData, total=False):
    """
    Same as :py:class:`ModifyBucketOptions`, but with the hard quota parameter
    being a string. Therefore, it is more prone to errors than
    :py:class:`ModifyBucketOptions`.
    THQ = Transformed Hard Quota.
    """

    description: str
    fullyQualifiedName: str
    hardQuota: str
    name: str  # A namespace cannot be renamed while the Hitachi API for Amazon S3 is enabled.  # noqa: E501
    owner: str
    replicationEnabled: bool
    searchEnabled: bool
    softQuota: int  # Must be between 10 and 95, inclusive.
    id: str
    indexingEnabled: bool


@dataclass
class POSTRequestDataWrapper:
    """
    Wrapper class for :py:class:`POSTRequestData` used for type checking.
    """

    data: POSTRequestData
    datatype: type[POSTRequestData]


NonStandardType = HardQuotaString
StandardType = str | int | bool
StandardTypeDict = dict[str, StandardType]


def value_is_StandardType(value: Any) -> TypeIs[StandardType]:  # noqa: ANN401
    """
    Type narrowing function for :py:type:`StandardType`.
    """
    return isinstance(value, StandardType)


def from_POSTRequestData_to_dict(
    options: POSTRequestData,
    transformation_functions: dict[
        str, Callable[[NonStandardType], StandardType]
    ],
) -> StandardTypeDict:
    """
    Helper function for turning a :py:class:`POSTRequestData` object or
    subclassed objects into a :py:type:`dict`. It achieves this by a somewhat
    *unorthodox* approach.
    """
    d: StandardTypeDict = {}
    for key, value in options.items():  # pyright: ignore[reportAssignmentType]
        value: NonStandardType | StandardType
        if value_is_StandardType(value):
            d[key] = value
        elif key in transformation_functions:
            transformation_function = transformation_functions[key]

            d[key] = transformation_function(value)

    return d


def from_ModifyBucketOptions_to_dict(
    options: ModifyBucketOptions,
) -> StandardTypeDict:
    """
    Helper function for turning a :py:class:`ModifyBucketOptions` into a
    :py:type:`dict`. It achieves this by a somewhat
    *unorthodox* approach.
    """
    return from_POSTRequestData_to_dict(
        options,
        {"hardQuota": lambda value: str(value["size"]) + " " + value["unit"]},
    )


def from_ModifyBucketOptionsTHQ_to_dict(
    options: ModifyBucketOptionsTHQ,
) -> StandardTypeDict:
    """
    Helper function for turning a :py:class:`ModifyBucketOptionsTHQ` into a
    :py:type:`dict`. It achieves this by a somewhat
    *unorthodox* approach.
    """
    return from_POSTRequestData_to_dict(options, {})


def to_ModifyBucketOptionsTHQ(
    options: ModifyBucketOptions,
) -> ModifyBucketOptionsTHQ:
    """
    Helper function for turning a :py:class:`ModifyBucketOptions` into a
    :py:class:`ModifyBucketOptionsTHQ`. It achieves this by a somewhat
    *unorthodox* approach.
    """
    return ModifyBucketOptionsTHQ(from_ModifyBucketOptions_to_dict(options))  # pyright: ignore[reportArgumentType]


# GET Response types -------------------------------------------------


class GETResponseData(TypedDict):
    """
    Super type for all :py:class:`TypedDict` sub types that are GET responses.
    """


class NamespaceInformation(GETResponseData):
    """
    The response for making a GET request at an endpoint like this:
    ``/namespaces/[name of bucket here]/``.
    """

    aclsUsage: str
    allowPermissionAndOwnershipChanges: bool
    appendEnabled: bool
    atimeSynchronizationEnabled: bool
    authAndAnonymousMinimumPermissions: dict
    authMinimumPermissions: dict
    authUsersAlwaysGrantedAllPermissions: bool
    customMetadataIndexingEnabled: bool
    customMetadataValidationEnabled: bool
    description: str
    directoryUsage: str
    dpl: str
    enterpriseMode: bool
    hardQuota: str
    indexingDefault: bool
    indexingEnabled: bool
    multipartUploadAutoAbortDays: int
    name: str
    optimizedFor: str
    owner: str
    ownerType: str
    replicationEnabled: bool
    retentionType: str
    s3UnversionedOverwrite: bool
    searchEnabled: bool
    serviceRemoteSystemRequests: bool
    softQuota: int
    tags: dict


class AllNamespaces(GETResponseData):
    """
    The response for making a GET request at an endpoint like this:
    ``/namespaces/``.
    """

    name: list[str]


UserAccountRolesLiterals = Literal[
    "ADMINISTRATOR",
    "MONITOR",
    "SECURITY",
    "COMPLIANCE",
    "SERVICE",
    "SEARCH",
]


class _UserAccountRoles(TypedDict):
    role: list[UserAccountRolesLiterals]


class UserAccount(GETResponseData):
    """
    The response for making a GET request at an endpoint like this:
    ``/userAccounts/[username here]/``.
    """

    allowNamespaceManagement: bool
    description: str
    enabled: bool
    forcePasswordChange: bool
    fullName: str
    roles: _UserAccountRoles
    username: str


class AllUserAccounts(GETResponseData):
    """
    The response for making a GET request at an endpoint like this:
    ``/userAccounts/``.
    """

    username: list[str]


class BucketStatistics(GETResponseData):
    """
    The response for making a GET request at an endpoint like this:
    ``/namespaces/[name of bucket here]/statistics/``.
    """

    customMetadataCount: int
    customMetadataSize: int
    ingestedVolume: int
    objectCount: int
    shredCount: int
    shredSize: int
    storageCapacityUsed: int


# Bucket types -------------------------------------------------


class Bucket(NamespaceInformation, BucketStatistics):
    """
    A :py:class:`TypedDict` that combines the elements of
    :py:class:`NamespaceInformation` and :py:class:`BucketStatistics`.
    """


# Object types -------------------------------------------------


class Object(TypedDict):
    """
    Super type for all :py:class:`TypedDict` sub types that are objects.
    """

    Key: str
    IsFile: ReadOnly[bool]


class FileObject(Object):
    """
    Type for modeling a file object.
    """

    IsFile: Literal[True]
    ETag: str
    LastModified: datetime
    Size: int
    StorageClass: ObjectStorageClassType


class FolderObject(Object):
    """
    Type for modeling a folder object.
    """

    IsFile: Literal[False]
    AcceptRanges: str
    CacheControl: str
    ContentLength: int
    ContentType: str
    ETag: str
    Expires: datetime
    ExpiresString: str
    LastModified: datetime
    Metadata: dict[str, Any]
    ResponseMetadata: _ResponseMetadata


def is_FileObject(obj: FolderObject | FileObject) -> TypeIs[FileObject]:
    """
    Type narrowing function for :py:type:`FileObject`.
    """
    return obj["IsFile"]


def is_FolderObject(obj: FolderObject | FileObject) -> TypeIs[FolderObject]:
    """
    Type narrowing function for :py:type:`FolderObject`.
    """
    return not obj["IsFile"]


class HeadObjectOutput(TypedDict):
    """
    Type for modeling a the output of
    :py:method`~NGPIris.HCPHandler.get_object_metadata`.
    """

    AcceptRanges: str
    CacheControl: str
    ContentLength: int
    ContentType: str
    ETag: str
    Expires: datetime
    ExpiresString: str
    LastModified: datetime
    Metadata: dict[str, Any]
    ResponseMetadata: _ResponseMetadata


class GetObjectOutput(HeadObjectOutput):
    """
    Type for modeling a the output of
    :py:method`~NGPIris.HCPHandler.get_object_data_and_metadata`.
    """

    Body: StreamingBody


class _ResponseMetadata(TypedDict):
    HTTPHeaders: dict[str, Any]
    HTTPStatusCode: int
    RetryAttempts: int


# Other types -------------------------------------------------


class UploadMode(Enum):
    """
    The different modes for uploads.
    """

    STANDARD = "standard"
    SIMPLE = "simple"
    EQUAL_PARTS = "equal_parts"


class ListObjectsInclude(Enum):
    """
    Enum for what to list when listing objects.
    """

    FILES = "files"
    FOLDERS = "folders"
    BOTH = "both"


# Mappings from one type to another --------------------------------------------


def from_HeadObjectOutput_to_FolderObject(
    head_object_output: HeadObjectOutput,
    key: str,
) -> FolderObject:
    """
    Convert :py:class:`HeadObjectOutput` to :py:class:`FolderObject`.
    """
    return FolderObject(
        Key=key,
        IsFile=False,
        AcceptRanges=head_object_output["AcceptRanges"],
        CacheControl=head_object_output["CacheControl"],
        ContentLength=head_object_output["ContentLength"],
        ContentType=head_object_output["ContentType"],
        ETag=head_object_output["ETag"],
        Expires=head_object_output["Expires"],
        ExpiresString=head_object_output["ExpiresString"],
        LastModified=head_object_output["LastModified"],
        Metadata=head_object_output["Metadata"],
        ResponseMetadata=head_object_output["ResponseMetadata"],
    )


def from_HeadObjectOutput_to_FileObject(
    head_object_output: HeadObjectOutput,
    key: str,
    storage_class: ObjectStorageClassType = "STANDARD",
) -> FileObject:
    """
    Convert :py:class:`HeadObjectOutput` to :py:class:`FileObject`.
    """
    return FileObject(
        Key=key,
        IsFile=True,
        ETag=head_object_output["ETag"],
        LastModified=head_object_output["LastModified"],
        Size=head_object_output["ContentLength"],
        StorageClass=storage_class,
    )


def from_ObjectTypeDef_to_FileObject(obj: ObjectTypeDef) -> FileObject:
    """
    Convert :py:class:`ObjectTypeDef` to :py:class:`FileObject`.
    """
    return FileObject(
        Key=obj.get("Key", ""),
        IsFile=True,
        ETag=obj.get("ETag", ""),
        LastModified=obj.get(
            "LastModified", datetime(1970, 1, 1, 0, 0, tzinfo=tzutc())
        ),
        Size=obj.get("Size", -1),
        StorageClass=obj.get("StorageClass", "STANDARD"),
    )


# -------------------------------------------------
