from typing import Literal, overload

from icecream import ic
from requests import HTTPError, Response, get, post

from NGPIris.hci.exceptions import (
    DataSuppliedToGETError,
)
from NGPIris.hcp.exceptions import (
    BadRequestError,
    IncorrectPostDataError,
    NotFoundError,
    NotSufficientPermissionsError,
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
        status_code = response.status_code
        match status_code:
            case 400:
                error_msg = response.headers.get("X-HCP-ErrorMessage")
                msg = (
                    (
                        "The request was not accepted. The following error "
                        "message was provided: " + error_msg
                    )
                    if error_msg
                    else (
                        "The request was not accepted. Unfortunately, no error "
                        "message was provided"
                    )
                )
                raise BadRequestError(msg)
            case 403:
                msg = (
                    "You lack the sufficient permissions "
                    "needed for your request"
                )
                raise NotSufficientPermissionsError(msg) from http_e
            case 404:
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
