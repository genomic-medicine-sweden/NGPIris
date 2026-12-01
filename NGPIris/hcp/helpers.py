import sys
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, overload

from requests import HTTPError, Response, get, post
from tqdm import tqdm

from NGPIris.hci.exceptions import (
    DataSuppliedToGETError,
)
from NGPIris.hcp.exceptions import (
    IncorrectPostDataError,
    MetadataCouldNotBeFoundError,
    NoBucketMountedError,
    NoStatusCodeSuppliedError,
    NotFoundError,
    NotSufficientPermissionsError,
    ObjectDoesNotExistError,
    OperationNotPermittedError,
    UnknownStatusCodeError,
)
from NGPIris.hcp.types import (
    ModifyBucketOptions,
    ModifyBucketOptionsTHQ,
    POSTRequestDataWrapper,
    StandardTypeDict,
    from_ModifyBucketOptions_to_dict,
    from_ModifyBucketOptionsTHQ_to_dict,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def create_access_control_policy(user_ID_permissions: dict[str, str]) -> dict:  # noqa: D103
    access_control_policy: dict[str, list] = {
        "Grants": [],
    }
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
        access_control_policy["Grants"].append(grantee)
    return access_control_policy


def raise_path_error(path: str) -> None:
    """
    Raise FileNotFoundError if the system path does not exist.

    :param path: Local system path

    :raises FileNotFoundError: If `path` does not exist
    """
    if not Path(path).exists():
        raise FileNotFoundError('"' + path + '"' + " does not exist")


def check_mounted[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """
    Decorator for checking if a bucket is mounted. This is meant to be used by
    class methods, hence the possibly odd typing.

    :param method: An arbitrary class method of the `HCPHandler` class

    :return: A decorated class method of the `HCPHandler` class
    """

    @wraps(method)
    def check_if_mounted(*args: P.args, **kwargs: P.kwargs) -> R:
        self = args[0]
        if not self.bucket_name:  # pyright: ignore[reportAttributeAccessIssue]
            msg = "No bucket is mounted"
            raise NoBucketMountedError(msg)
        return method(*args, **kwargs)

    return check_if_mounted


def operation_response_code_handler(
    response: dict,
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
    """
    metadata: dict = response.get("ResponseMetadata", {})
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
        msg = "MetadataCouldNotBeFoundError.__doc__"
        raise MetadataCouldNotBeFoundError(msg)


def progress_bar_handler[**P, R](
    show_progress_bar: bool,
    file_size: int,
    desc: str,
    method: Callable[P, R],
    method_kwargs: dict,
) -> None:
    """
    Helper function for progressbar logic.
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
) -> dict[Any, Any]: ...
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
) -> dict[Any, Any] | None:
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

    return dict(response.json()) if request_type == "GET" else None
