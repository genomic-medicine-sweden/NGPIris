import base64
import hashlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from bitmath import Byte, GiB, MiB, TiB
from tqdm import tqdm

from NGPIris._vendor.types_boto3.types_boto3_s3.type_defs import (
    AccessControlPolicyTypeDef,
    DeleteObjectsOutputTypeDef,
    ResponseMetadataTypeDef,
)
from NGPIris.hcp.exceptions import (
    MetadataCouldNotBeFoundError,
    NoStatusCodeSuppliedError,
    ObjectDoesNotExistError,
    OperationNotPermittedError,
    UnknownStatusCodeError,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from botocore.exceptions import ClientError


def create_access_control_policy(
    user_ID_permissions: dict[str, str],
) -> AccessControlPolicyTypeDef:
    """
    Creates a `AccessControlPolicyTypeDef` typed dictionary for given
    `user_ID_permissions`.
    """
    grants = []
    for user_ID, permission in user_ID_permissions.items():
        if permission not in [
            "FULL_CONTROL",
            "WRITE",
            "WRITE_ACP",
            "READ",
            "READ_ACP",
        ]:
            print("Invalid permission option:", permission)
            sys.exit()
        grantee = {
            "Grantee": {
                "ID": user_ID,
                "Type": "CanonicalUser",
            },
            "Permission": permission,
        }
        grants.append(grantee)
    return AccessControlPolicyTypeDef(
        {
            "Grants": grants,
        }
    )


def raise_path_error(path: str) -> None:
    """
    Raise FileNotFoundError if the system path does not exist.

    :param path: Local system path

    :raises FileNotFoundError: If `path` does not exist
    """
    if not Path(path).exists():
        raise FileNotFoundError('"' + path + '"' + " does not exist")


def _response_metadata_code_handler(
    metadata: ResponseMetadataTypeDef | None,
    operation: str,
    obj: str | dict | None = None,
    bucket: str | None = None,
) -> None:
    """
    Raises errors for different status codes.

    :raises OperationNotPermittedError: If status code is 403

    :raises ObjectDoesNotExistError: If status code is 404

    :raises NoStatusCodeSuppliedError: If there is no status code
    """
    if metadata:
        status_code: int | None = metadata.get("HTTPStatusCode")
        match status_code:
            case 200:
                pass
            case 403:
                msg = (
                    "You do not have enough permissions (status code 403) for "
                    "the following operation: " + operation
                )
                raise OperationNotPermittedError(msg)
            case 404:
                match obj:
                    case str():
                        bucket_str = "' in bucket '" + bucket if bucket else ""
                        msg = (
                            "The object '"
                            + obj
                            + bucket_str
                            + "' that was part of the operation could not be "
                            "found"
                        )
                    case dict():
                        msg = (
                            "The object that was part of the operation could"
                            "not be found: " + str(obj)
                        )
                    case _:
                        msg = (
                            "An object that was part of the operation could "
                            "not be found"
                        )
                raise ObjectDoesNotExistError(msg)
            case None:
                msg = "No status code was supplied in the operation response"
                raise NoStatusCodeSuppliedError(msg)
            case _:
                msg = (
                    "The status code "
                    + str(status_code)
                    + " is not among known status codes. Please report this to "
                    + "the NGP development team"
                )
                raise UnknownStatusCodeError(msg)
    else:
        msg = str(MetadataCouldNotBeFoundError.__doc__)
        raise MetadataCouldNotBeFoundError(msg)


def client_error_response_code_handler(
    error: ClientError,
    operation: str,
    obj: str | dict | None = None,
    bucket: str | None = None,
) -> None:
    """
    Check for status codes from response. If it's anything but 200, raise
    errors.

    :param response: The response dictionary from an S3 operation

    :param operation:
        The type of operation that will be displayed in the error
        message.

    :raises OperationNotPermittedError: If status code is 403

    :raises ObjectDoesNotExistError: If status code is 404

    :raises NoStatusCodeSuppliedError: If there is no status code
    """
    metadata = error.response.get("ResponseMetadata")
    _response_metadata_code_handler(metadata, operation, obj, bucket)  # pyright: ignore[reportArgumentType]


def delete_object_response_code_handler(
    response: DeleteObjectsOutputTypeDef,
    obj: str | dict | None = None,
    bucket: str | None = None,
) -> None:
    """
    Check for status codes from response. If it's anything but 200, raise
    errors.

    :param response: The response dictionary from an S3 operation

    :param operation:
        The type of operation that will be displayed in the error
        message.

    :raises OperationNotPermittedError: If status code is 403

    :raises ObjectDoesNotExistError: If status code is 404

    :raises NoStatusCodeSuppliedError: If there is no status code
    """
    metadata = response.get("ResponseMetadata")
    _response_metadata_code_handler(metadata, "Delete", obj, bucket)


def progress_bar_handler[**P, R](
    show_progress_bar: bool,
    file_size: int,
    desc: str,
    method: Callable[P, R],
    method_kwargs: dict,
) -> None:
    """
    Helper function for progress bar logic.
    """

    def _progress_bar_handler(*args: P.args, **kwargs: P.kwargs) -> None:
        if show_progress_bar:
            with tqdm(
                total=file_size,
                unit="B",
                unit_scale=True,
                desc=desc,
            ) as pbar:
                kwargs["Callback"] = lambda bytes_transferred: pbar.update(  # noqa: PLW0108
                    bytes_transferred,
                )
                method(*args, **kwargs)
        else:
            method(*args, **kwargs)

    _progress_bar_handler(**method_kwargs)  # pyright: ignore[reportCallIssue]


def add_content_md5_to_headers(params: dict, **kwargs) -> None:  # noqa: ARG001
    """
    Function for adding the Content-MD5 header to the
    `before-call.s3.DeleteObjects` event. The reason for this is because the HCP
    requires it and is not supplied automatically since `boto3==1.36.0`.
    """
    # Hash the exact serialized XML request body, not the Python Delete dict.
    digest = hashlib.md5(
        params["body"],
        usedforsecurity=False,
    ).digest()

    params["headers"]["Content-MD5"] = base64.b64encode(digest).decode("ascii")


def dynamic_chunksize_and_concurrency(file_size: Byte) -> tuple[int, int]:
    """
    Return a tuple consisting of a chunksize and max_concurrency based on a file
    size.
    """
    less_than: Callable[[MiB | GiB | TiB], bool] = lambda size: file_size < size  # noqa: E731
    if less_than(MiB(16)):
        t = (int(MiB(8).bytes), 1)
    elif less_than(MiB(100)):
        t = (int(MiB(8).bytes), 10)
    elif less_than(MiB(512)):
        t = (int(MiB(16).bytes), 10)
    elif less_than(GiB(1)):
        t = (int(MiB(64).bytes), 10)
    elif less_than(GiB(10)):
        t = (int(MiB(64).bytes), 20)
    elif less_than(GiB(100)):
        t = (int(MiB(128).bytes), 20)
    elif less_than(TiB(1)):
        t = (int(MiB(256).bytes), 20)
    else:
        t = (int(MiB(512).bytes), 20)

    return t
