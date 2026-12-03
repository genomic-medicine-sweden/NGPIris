import base64
import hashlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, overload

from requests import HTTPError, Response, get, post
from tqdm import tqdm
from types_boto3_s3.type_defs import (
    AccessControlPolicyTypeDef,
    DeleteObjectsOutputTypeDef,
    ResponseMetadataTypeDef,
)

from NGPIris.hci.exceptions import (
    DataSuppliedToGETError,
)
from NGPIris.hcp.exceptions import (
    IncorrectPostDataError,
    MetadataCouldNotBeFoundError,
    NoStatusCodeSuppliedError,
    NotFoundError,
    NotSufficientPermissionsError,
    ObjectDoesNotExistError,
    OperationNotPermittedError,
    UnknownStatusCodeError,
)
from NGPIris.hcp.types import (
    GETResponseData,
    ModifyBucketOptions,
    ModifyBucketOptionsTHQ,
    POSTRequestDataWrapper,
    StandardTypeDict,
    from_ModifyBucketOptions_to_dict,
    from_ModifyBucketOptionsTHQ_to_dict,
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


def _get_transformed_post_data(
    post_data_wrapper: POSTRequestDataWrapper | None = None,
) -> StandardTypeDict:
    """
    This function is a bit *cursed*, but the point of it is to type narrow
    albeit in a somewhat unorthodox way.
    """
    if post_data_wrapper:
        post_data = post_data_wrapper.data
        datatype = post_data_wrapper.datatype
        if datatype is ModifyBucketOptions:
            return from_ModifyBucketOptions_to_dict(
                post_data  # pyright: ignore[reportArgumentType]
            )
        elif datatype is ModifyBucketOptionsTHQ:  # noqa: RET505
            return from_ModifyBucketOptionsTHQ_to_dict(
                post_data  # pyright: ignore[reportArgumentType]
            )
    msg = "The given request POST data is not correct."
    raise IncorrectPostDataError(msg)


def _handle_MAPI_response(response: Response, url: str) -> None:
    try:
        response.raise_for_status()
    except HTTPError as http_e:
        if response.status_code == 403:  # noqa: PLR2004
            msg = "You lack the sufficient permissions needed for your request"
            raise NotSufficientPermissionsError(msg) from http_e
        if response.status_code == 404:  # noqa: PLR2004
            msg = "The request URL " + str(url) + " could not be found"
            raise NotFoundError(msg) from http_e
        raise


@overload
def make_MAPI_request(
    url: str,
    token: str,
    use_ssl: bool,
    request_type: Literal["GET"],
    additional_headers: dict[str, str] | None = None,
    post_data_wrapper: None = None,
) -> GETResponseData: ...
@overload
def make_MAPI_request(
    url: str,
    token: str,
    use_ssl: bool,
    request_type: Literal["POST"],
    additional_headers: dict[str, str] | None = None,
    post_data_wrapper: POSTRequestDataWrapper | None = None,
) -> None: ...
def make_MAPI_request(
    url: str,
    token: str,
    use_ssl: bool,
    request_type: Literal["GET", "POST"],
    additional_headers: dict[str, str] | None = None,
    post_data_wrapper: POSTRequestDataWrapper | None = None,
) -> GETResponseData | None:
    """
    Function for making either a ``GET`` or ``POST`` request to the HCP
    Management API (MAPI).

    :param url: The endpoint URL for the MAPI request.

    :param token: Authentication token for the endpoint.

    :param use_ssl: Boolean choice between using SSL

    :param request_type: Choice request type

    :param additional_headers: Optional additional headers

    :param post_data_wrapper:
        Wrapper class object containing ``POST`` data if that option was picked
        in :py:obj:`request_type`

    :raises NotSufficientPermissionsError:
        If sufficient permissions was not supplied for your request

    :raises NotFoundError:
        If the request :py:obj:`url` could not be found

    :return:
        Either a response in the form of a :py:type:`dict` if the
        :py:obj:`request_type` is ``GET``, otherwise :py:type:`None`
    """
    if additional_headers is None:
        additional_headers = {}

    if (request_type == "GET") and post_data_wrapper:
        msg = "Request type is set to GET, but data was also supplied"
        raise DataSuppliedToGETError(msg)

    base_headers = {
        "Authorization": "HCP " + token,
        "Cookie": "hcp-ns-auth=" + token,
        "Accept": "application/json",
    }
    headers = base_headers | additional_headers
    match request_type:
        case "GET":
            response = get(
                url,
                headers=headers,
                verify=use_ssl,
                timeout=60,
            )
        case "POST":
            transformed_post_data = _get_transformed_post_data(
                post_data_wrapper
            )

            response = post(
                url,
                json=transformed_post_data,
                headers=headers,
                verify=use_ssl,
                timeout=60,
            )

    _handle_MAPI_response(response, url)

    return (
        GETResponseData(dict(response.json()))  # pyright: ignore[reportArgumentType]
        if request_type == "GET"
        else None
    )
