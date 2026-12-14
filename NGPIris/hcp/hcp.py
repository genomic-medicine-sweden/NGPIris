import re
from collections import OrderedDict
from configparser import ConfigParser
from enum import Enum
from pathlib import Path
from sys import setrecursionlimit
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote
from warnings import deprecated
from xml.etree import ElementTree as ET

from bitmath import SI, Byte, TiB
from bitmath import parse_string as bitmath_parse
from boto3 import client
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import ClientError, EndpointConnectionError
from parse import Result, parse
from requests import post
from typing_extensions import Generator  # noqa: UP035
from urllib3 import disable_warnings

from NGPIris._vendor.types_boto3.types_boto3_s3.type_defs import (
    DeleteTypeDef,
    GetBucketAclOutputTypeDef,
    GetObjectAclOutputTypeDef,
)
from NGPIris.hcp.exceptions import (
    BucketForbiddenError,
    BucketNotFoundError,
    DownloadLimitReachedError,
    IsFileObjectError,
    IsFolderObjectError,
    NoBucketMountedError,
    NotAValidTenantError,
    ObjectAlreadyExistError,
    ObjectDoesNotExistError,
    SubfolderError,
    UnableToParseEndpointError,
    UnallowedCharacterError,
    UnknownBucketError,
)
from NGPIris.hcp.helpers import (
    add_content_md5_to_headers,
    client_error_response_code_handler,
    create_access_control_policy,
    delete_object_response_code_handler,
    progress_bar_handler,
    raise_path_error,
)
from NGPIris.hcp.mapi_helpers import make_MAPI_request
from NGPIris.hcp.types import (
    AllNamespaces,
    AllUserAccounts,
    GETResponseData,
    ModifyBucketOptions,
    NamespaceInformation,
    POSTRequestDataWrapper,
    UserAccount,
    UserAccountRolesLiterals,
)
from NGPIris.parse_credentials import CredentialsHandler
from NGPIris.utils.deprecation import _add_deprecation_in_doc_string

if TYPE_CHECKING:
    from botocore.paginate import PageIterator, Paginator

    from NGPIris.hcp.types import MQE_QueryResult

_KB = 1024
_MB = _KB * _KB

_MOVE_FILE_DEP_MSG = (
    ":py:meth:`move_file` has been deprecated due to resulting in "
    "replication errors on the HCP."
)


class HCPHandler:
    """
    Class for handling HCP requests.
    """

    def __init__(
        self,
        credentials: str | dict[str, str],
        use_ssl: bool = False,
        custom_config_path: str = "",
    ) -> None:
        """
        Constructor for the :py:class:`HCPHandler` class.

        :param credentials:
            If ``credentials`` is a :py:type:`str`, then it will be interpreted
            as a path to the JSON credentials file. If ``credentials`` is a
            :py:type:`dict`, then a dictionary with the appropriate HCP
            credentials is expected::

                {
                    "endpoint" : "",
                    "username" : "",
                    "password" : ""
                }.
        :param use_ssl: Boolean choice between using SSL
        :param custom_config_path:
            Path to a .ini file for customs settings regarding download and
            upload
        :raise NotAValidTenantError:
            If the tenant in the specified endpoint is not valid
        :raise UnableToParseEndpointError: The endpoint could not be parsed
        """
        # Determine type of `credentials`
        if type(credentials) is str:
            parsed_credentials = CredentialsHandler(credentials).hcp

            self.endpoint = "https://" + parsed_credentials["endpoint"]
            self.username = (
                parsed_credentials["username"]
                if parsed_credentials.get("username")
                else parsed_credentials["aws_access_key_id"]
            )
            self.password = (
                parsed_credentials["password"]
                if parsed_credentials.get("password")
                else parsed_credentials["aws_secret_access_key"]
            )
        elif type(credentials) is dict:
            self.endpoint = "https://" + credentials["endpoint"]
            self.username = (
                credentials["username"]
                if credentials.get("username")
                else credentials["aws_access_key_id"]
            )
            self.password = (
                credentials["password"]
                if credentials.get("password")
                else credentials["aws_secret_access_key"]
            )

        # A lookup table for GMC names to HCP tenant names
        gmc_tenant_map = {
            "gmc-joint": "vgtn0008",
            "gmc-west": "vgtn0012",
            "gmc-southeast": "vgtn0014",
            "gmc-south": "vgtn0015",
            "gmc-orebro": "vgtn0016",
            "gmc-karolinska": "vgtn0017",
            "gmc-north": "vgtn0018",
            "gmc-uppsala": "vgtn0019",
        }

        self.tenant = None
        for endpoint_format_string in [
            "https://{}.ngp-fs1000.vgregion.se",
            "https://{}.ngp-fs2000.vgregion.se",
            "https://{}.ngp-fs3000.vgregion.se",
            "https://{}.hcp1.vgregion.se",
            "https://{}.vgregion.sjunet.org",
        ]:
            tenant_parse = parse(endpoint_format_string, self.endpoint)
            if type(tenant_parse) is Result:
                tenant = str(tenant_parse[0])
                if (
                    endpoint_format_string == "https://{}.vgregion.sjunet.org"
                ):  # Check if endpoint is Sjunet
                    mapped_tenant = gmc_tenant_map.get(tenant)
                    if mapped_tenant:
                        self.tenant = mapped_tenant
                    else:
                        raise NotAValidTenantError(
                            'The provided tenant name, "'
                            + tenant
                            + '", is not a valid tenant name. Hint: did you'
                            + "spell it correctly?",
                        )
                else:
                    self.tenant = tenant

                break

        if not self.tenant:
            raise UnableToParseEndpointError(
                'Unable to parse endpoint, "'
                + self.endpoint
                + '". Make sure that you have entered the correct endpoint in'
                + "your credentials JSON file. "
                + 'Hints:\n - The endpoint should *not* contain "https://" or'
                + "port numbers\n - Is the endpoint spelled correctly?",
            )
        self.base_request_url = (
            self.endpoint + ":9090/mapi/tenants/" + self.tenant
        )
        self.token = self.username + ":" + self.password
        self.bucket_name = None
        self.use_ssl = use_ssl

        if not self.use_ssl:
            disable_warnings()

        s3_config = Config(
            s3={
                "addressing_style": "path",
                "payload_signing_enabled": True,
            },
            signature_version="s3v4",
        )

        self.s3_client = client(
            "s3",
            aws_access_key_id=self.username,
            aws_secret_access_key=self.password,
            endpoint_url=self.endpoint,
            verify=self.use_ssl,
            config=s3_config,
        )

        self.s3_client.meta.events.register(
            "before-call.s3.DeleteObjects",
            add_content_md5_to_headers,
            unique_id="delete-objects-content-md5",
        )

        if custom_config_path:  # pragma: no cover
            ini_config = ConfigParser()
            ini_config.read(custom_config_path)

            self.transfer_config = TransferConfig(
                multipart_threshold=ini_config.getint(
                    "hcp",
                    "multipart_threshold",
                ),
                max_concurrency=ini_config.getint("hcp", "max_concurrency"),
                multipart_chunksize=ini_config.getint(
                    "hcp",
                    "multipart_chunksize",
                ),
                use_threads=ini_config.getboolean("hcp", "use_threads"),
            )
        else:
            self.transfer_config = TransferConfig(
                multipart_threshold=10 * _MB,
                max_concurrency=30,
                multipart_chunksize=40 * _MB,
                use_threads=True,
            )

    # ---------------------------- MAPI methods ----------------------------

    def get_MAPI_request(self, path_extension: str = "") -> GETResponseData:
        """
        Make a GET request to the HCP in order to use the builtin MAPI.

        :param path_extension:
            Extension for the base request URL

        :return: The response as a dictionary
        """
        return make_MAPI_request(
            self.base_request_url + path_extension,
            self.token,
            self.use_ssl,
            "GET",
        )

    def post_MAPI_request(
        self,
        path_extension: str = "",
        post_data_wrapper: POSTRequestDataWrapper | None = None,
    ) -> None:
        """
        Make a POST request to the HCP in order to use the builtin MAPI.

        :param path_extension:
            Extension for the base request URL

        """
        make_MAPI_request(
            self.base_request_url + path_extension,
            self.token,
            self.use_ssl,
            "POST",
            additional_headers={"Content-Type": "application/json"},
            post_data_wrapper=post_data_wrapper,
        )

    # ---------------------------- Common MAPI methods -------------------------
    def _get_all_namespaces(self) -> AllNamespaces:
        return self.get_MAPI_request("/namespaces")  # pyright: ignore[reportReturnType]

    def _get_namespace_information(self, bucket: str) -> NamespaceInformation:
        return self.get_MAPI_request("/namespaces/" + bucket)  # pyright: ignore[reportReturnType]

    def _get_all_user_accounts(self) -> AllUserAccounts:
        return self.get_MAPI_request("/userAccounts/")  # pyright: ignore[reportReturnType]

    def _get_user_account(self, username: str) -> UserAccount:
        return self.get_MAPI_request(  # pyright: ignore[reportReturnType]
            "/userAccounts/" + username
        )

    # ---------------------------- Private methods ----------------------------

    def _get_mounted_bucket(self) -> str:
        if not self.bucket_name:
            msg = "No bucket is mounted"
            raise NoBucketMountedError(msg)
        return self.bucket_name

    # ---------------------------- User methods ----------------------------

    def get_users(self) -> list[str]:
        """
        Get a list of users on the tenant.

        :return: List of users on the tenant
        """
        return self._get_all_user_accounts().get("username", [])

    def get_user_roles(self, username: str) -> list[UserAccountRolesLiterals]:
        """
        Get the user roles for a given user on the tenant.

        :param username: A username on the tenant

        :return: List of roles the user has
        """
        return self._get_user_account(username).get("roles").get("role")

    def is_user_admin(self, username: str) -> bool:
        """
        Predicate for checking if a given user has the admin role.

        :param username: The user name

        """
        return "ADMINISTRATOR" in self.get_user_roles(username)

    # ---------------------------- Util methods ----------------------------

    def test_connection(self, bucket_name: str = "") -> dict:
        """
        Test the connection to the mounted bucket or another bucket which is
        supplied as the argument ``bucket_name``.

        :param bucket_name:
            The name of the bucket to be mounted.

        :raises NoBucketMountedError: If no bucket is selected
        :raises EndpointConnectionError: If the endpoint can't be reached
        :raises BucketNotFoundError: If no bucket of that name was found
        :raises Exception: Other exceptions

        :return: A dictionary of the response
        """
        if not bucket_name and self.bucket_name:
            bucket_name = self.bucket_name
        elif bucket_name:
            pass
        else:
            msg = (
                "No bucket selected. Either use `mount_bucket` first or "
                "supply the optional `bucket_name` parameter for "
                "`test_connection`"
            )
            raise NoBucketMountedError(msg)

        response = {}
        try:
            response = dict(self.s3_client.head_bucket(Bucket=bucket_name))
        except EndpointConnectionError:  # pragma: no cover
            raise
        except ClientError as e:
            response_metadata = e.response.get("ResponseMetadata")
            if response_metadata:
                status_code = response_metadata.get(
                    "HTTPStatusCode",
                    -1,
                )
            else:
                msg = "An unknown error when connecting to the bucket occurred"
                raise UnknownBucketError(msg) from e
            match status_code:
                case 404:
                    raise BucketNotFoundError(
                        'Bucket "' + bucket_name + '" was not found',
                    ) from e
                case 403:
                    raise BucketForbiddenError(
                        'Bucket "'
                        + bucket_name
                        + '" could not be accessed due to lack of permissions',
                    ) from e
        except Exception:  # pragma: no cover
            raise

        return response

    # ---------------------------- Bucket methods ----------------------------

    def mount_bucket(self, bucket_name: str) -> None:
        """
        Mount bucket that is to be used. This method needs to executed in order
        for most of the other methods to work. It mainly concerns operations
        with download and upload.

        :param bucket_name: The name of the bucket to be mounted
        """
        # Check if bucket exist
        self.test_connection(bucket_name=bucket_name)
        self.bucket_name = bucket_name

    def create_bucket(self, bucket_name: str) -> None:
        """
        Create a bucket. The user in the given credentials will be the owner of
        the bucket.

        :param bucket_name: Name of the new bucket
        """
        self.s3_client.create_bucket(
            Bucket=bucket_name,
        )

    def delete_bucket(self, bucket: str) -> None:
        """
        Delete a specified bucket.

        :param bucket: The bucket to be deleted
        """
        # If the deletion was not successful, `self.s3_client.delete_bucket`
        # would have thrown an error
        self.s3_client.delete_bucket(
            Bucket=bucket,
        )

    def modify_bucket(self, bucket: str, options: ModifyBucketOptions) -> None:
        """
        Modify a specified bucket.

        :param bucket: The bucket to be modified

        :param options:
            The settings to modify and the value to make the replacement with
        """
        self.post_MAPI_request(
            "/namespaces/" + bucket + "/",
            POSTRequestDataWrapper(options, ModifyBucketOptions),
        )

    class ListBucketsOutputMode(Enum):
        FULL = "full"
        EXTENDED = "extended"
        SIMPLE = "simple"
        MINIMAL = "minimal"
        BUCKET_ONLY = "bucket_only"

    def list_buckets(
        self,
        output_mode: ListBucketsOutputMode = ListBucketsOutputMode.EXTENDED,
    ) -> list[dict[str, Any]]:
        """
        List all available buckets at endpoint along with statistics for each
        bucket.

        :return: A list of buckets and their statistics
        """
        response = self._get_all_namespaces()
        buckets: list[str] = response["name"]
        output_list = []
        for bucket in buckets:
            stats = self.get_MAPI_request(
                "/namespaces/" + bucket + "/statistics"
            )
            init_bucket_information = self._get_namespace_information(bucket)

            base = {"Bucket": bucket}

            # Turn headers from camelCase to human readable text
            stats = {
                re.sub(r"(?<=[a-z])([A-Z])", r" \1", k).capitalize(): _
                for k, _ in stats.items()
            }
            bucket_information = {
                re.sub(r"(?<=[a-z])([A-Z])", r" \1", k).capitalize(): _
                for k, _ in init_bucket_information.items()
            }

            stats["Ingested volume"] = str(
                Byte(stats["Ingested volume"]).best_prefix(SI)
            )

            storage_capacity_used_bytes = Byte(
                stats["Storage capacity used"]
            ).best_prefix(SI)
            stats["Storage capacity used"] = str(storage_capacity_used_bytes)

            hard_quota_bytes = bitmath_parse(
                bucket_information["Hard quota"]
            ).best_prefix(SI)
            bucket_information["Hard quota"] = str(hard_quota_bytes)

            bucket_information["Soft quota (%)"] = bucket_information[
                "Soft quota"
            ]
            del bucket_information["Soft quota"]

            extra_info = {
                "Storage capacity used (%)": round(
                    storage_capacity_used_bytes / hard_quota_bytes, 3
                )
                * 100
            }

            fields = base | stats | bucket_information | extra_info

            match output_mode:
                case HCPHandler.ListBucketsOutputMode.FULL:
                    output_list.append(fields)

                case HCPHandler.ListBucketsOutputMode.EXTENDED:
                    field_order = [
                        "Bucket",
                        "Ingested volume",
                        "Storage capacity used",
                        "Hard quota",
                        "Storage capacity used (%)",
                        "Soft quota (%)",
                        "Object count",
                        "Owner",
                        "Description",
                    ]

                    output_list.append(
                        OrderedDict(
                            (field, fields[field]) for field in field_order
                        )
                    )

                case HCPHandler.ListBucketsOutputMode.SIMPLE:
                    field_order = [
                        "Bucket",
                        "Storage capacity used",
                        "Hard quota",
                        "Storage capacity used (%)",
                        "Owner",
                        "Description",
                    ]
                    output_list.append(
                        OrderedDict(
                            (field, fields[field]) for field in field_order
                        )
                    )

                case HCPHandler.ListBucketsOutputMode.MINIMAL:
                    field_order = [
                        "Bucket",
                        "Storage capacity used (%)",
                        "Object count",
                    ]
                    output_list.append(
                        OrderedDict(
                            (field, fields[field]) for field in field_order
                        )
                    )

                case HCPHandler.ListBucketsOutputMode.BUCKET_ONLY:
                    output_list.append(base)
        return output_list

    # ---------------------------- Object primitive methods --------------------

    def get_object(self, key: str) -> dict:
        """
        Get object data and metadata.

        :param key: Object key

        :return: Dictionary with object data and metadata
        """
        try:
            response = dict(
                self.s3_client.get_object(
                    Bucket=self._get_mounted_bucket(),
                    Key=key,
                ),
            )
        except ClientError as e:
            error = e.response.get("Error")
            error_code = error.get("Code", "Unknown") if error else "Unknown"
            if error_code == "NoSuchKey":
                msg = "The object " + key + " does not exist"
                raise ObjectDoesNotExistError(msg) from e
            raise
        else:
            return response

    def get_object_metadata(self, key: str) -> dict:
        """
        Retrieve object metadata.

        :param key: The object name

        :return: A dictionary containing the object metadata
        """
        try:
            metadata_response = dict(
                self.s3_client.head_object(
                    Bucket=self._get_mounted_bucket(), Key=key
                )
            )
        except ClientError as e:
            client_error_response_code_handler(
                e, "Get object metadata", key, self.bucket_name
            )
            # This `raise` is most likely useless, but acts as fallback
            # if `client_error_response_code_handler` does not raise any
            # exception
            raise
        else:
            return metadata_response

    def _is_object_folder(self, object_path: str) -> bool:
        end_with_slash = object_path.endswith("/")
        size_is_none = (
            self.get_object_metadata(object_path).get("Size", None) is None
        )
        return end_with_slash and size_is_none

    def raise_error_if_object_is_file(self, object_path: str) -> None:
        """
        Raises an error if ``object_path`` is a file.

        :param object_path: The path to the object

        :raises IsFileObjectError: If ``object_path`` is a file
        """
        if not self._is_object_folder(object_path):
            msg = "The object " + object_path + " is a file"
            raise IsFileObjectError(msg)

    def raise_error_if_object_is_folder(self, object_path: str) -> None:
        """
        Raises an error if ``object_path`` is a folder.

        :param object_path: The path to the object

        :raises IsFolderObjectError: If ``object_path`` is a folder
        """
        if self._is_object_folder(object_path):
            msg = "The object " + object_path + " is a folder"
            raise IsFolderObjectError(msg)

    def object_exists(self, key: str) -> bool:
        """
        Check if a given object is in the mounted bucket.

        :param key: The object name

        :return: True if the object exist, otherwise False
        """
        try:
            self.get_object_metadata(key)
        except ObjectDoesNotExistError:
            return False
        except:
            raise
        else:
            return True

    class ListObjectsOutputMode(Enum):
        SIMPLE = "simple"
        EXTENDED = "extended"
        MINIMAL = "minimal"

    # ---------------------------- Object methods ----------------------------

    def list_objects(  # noqa: C901
        self,
        path_key: str = "",
        output_mode: ListObjectsOutputMode = ListObjectsOutputMode.EXTENDED,
        files_only: bool = False,
    ) -> Generator[dict[str, Any], Any]:
        r"""
        List all objects in the mounted bucket as a generator.
        If one wishes to get the result as a list, use :py:type:`list` to
        type cast the generator.

        :param path_key:
            Filter string for which keys to list, specifically for finding
            objects in certain folders. Defaults to \"the root\" of the bucket
        :param output_mode: The upload mode of the transfer.
        :param files_only: If True, only yield file objects.
        :yield: A generator of all objects in specified folder in a bucket
        """

        def _format_output_dictionary(
            key: str,
            object_metadata: dict,
            is_file: bool,
            output_mode: HCPHandler.ListObjectsOutputMode,
        ) -> dict[str, Any]:
            base = {
                "Key": key,
                "IsFile": is_file,
            }

            match output_mode:
                case HCPHandler.ListObjectsOutputMode.MINIMAL:
                    return base

                case HCPHandler.ListObjectsOutputMode.SIMPLE:
                    return base | {
                        "LastModified": object_metadata["LastModified"],
                        "Size": object_metadata.get("Size", ""),
                    }

                case HCPHandler.ListObjectsOutputMode.EXTENDED:
                    return base | {
                        "LastModified": object_metadata["LastModified"],
                        "Size": object_metadata.get("Size", ""),
                        "ETag": object_metadata["ETag"],
                    }

        # If `path_key` is the empty string then everything is fine
        if path_key:
            self.raise_error_if_object_is_file(path_key)

        paginator: Paginator = self.s3_client.get_paginator("list_objects_v2")
        pages: PageIterator = paginator.paginate(
            Bucket=self._get_mounted_bucket(),
            Prefix=path_key,
            Delimiter="/",
        )

        for page in pages:
            page: dict | None
            # Check if `page` is None
            if not page:
                # Defensive: paginator shouldn't normally yield falsy pages
                continue

            if not files_only:
                # Hide folder objects when flag `files_only` is True
                # Handle folder objects before file objects
                for folder_object in page.get("CommonPrefixes", []):
                    folder_object: dict
                    key = folder_object["Prefix"]
                    folder_object_metadata = self.get_object_metadata(
                        key,
                    )
                    yield _format_output_dictionary(
                        key, folder_object_metadata, False, output_mode
                    )

            # Handle file objects
            for file_object_metadata in page.get("Contents", []):
                file_object_metadata: dict
                key = file_object_metadata["Key"]
                if key != path_key:
                    yield _format_output_dictionary(
                        key, file_object_metadata, True, output_mode
                    )

    def download_file(
        self,
        key: str,
        filename: str,
        show_progress_bar: bool = True,
    ) -> None:
        """
        Download one object file from the mounted bucket.

        :param key: Name of the object

        :param filename: New name of the object

        :param show_progress_bar:
            Boolean choice of displaying a progress bar.

        :raises ObjectDoesNotExistError:
            If the object does not exist in the bucket

        :raises ClientError:
            Underlying botocore exception.
            https://boto3.amazonaws.com/v1/documentation/api/latest/guide/error-handling.html#aws-service-exceptions
        :raises Exception: Other exceptions
        """
        self.raise_error_if_object_is_folder(key)
        file_size: int = self.get_object_metadata(key)["ContentLength"]
        progress_bar_handler(
            show_progress_bar,
            file_size,
            key,
            self.s3_client.download_file,
            {
                "Key": key,
                "Filename": filename,
                "Bucket": self._get_mounted_bucket(),
                "Config": self.transfer_config,
            },
        )

    def download_folder(
        self,
        folder_key: str,
        local_folder_path: str,
        use_download_limit: bool = False,
        download_limit_in_bytes: Byte = TiB(1).to_Byte(),  # noqa: B008
        show_progress_bar: bool = True,
    ) -> None:
        """
        Download multiple objects from a folder in the mounted bucket.

        :param folder_key: Name of the folder

        :param local_folder_path:
            Path to a folder on your local system where the contents of the
            objects can be put

        :param use_download_limit:
            Boolean choice for using a download limit.

        :param download_limit_in_bytes:
            The optional download limit in :py:class:`Byte` (from the package
            :py:mod:`bitmath`).

        :param show_progress_bar:
            Boolean choice of displaying a progress bar.

        :raises ObjectDoesNotExistError:
            If the object does not exist in the bucket

        :raises DownloadLimitReachedError:
            If download limit was reached while downloading files

        :raises NotADirectoryError: If local_folder_path is not a directory
        """
        self.raise_error_if_object_is_file(folder_key)

        if Path(local_folder_path).is_dir():
            current_download_size_in_bytes = Byte(
                0,
            )  # For tracking download limit
            (Path(local_folder_path) / Path(folder_key)).mkdir(
                parents=True, exist_ok=True
            )  # Create "base folder"
            for hcp_object in self.list_objects(
                folder_key,
            ):  # Build the tree with directories or add files:
                p = Path(local_folder_path) / Path(hcp_object["Key"])
                if not hcp_object["IsFile"]:  # If the object is a "folder"
                    p.mkdir(parents=True, exist_ok=True)
                    self.download_folder(
                        folder_key=str(hcp_object["Key"]),
                        local_folder_path=local_folder_path,
                        use_download_limit=use_download_limit,
                        show_progress_bar=show_progress_bar,
                        download_limit_in_bytes=download_limit_in_bytes
                        - current_download_size_in_bytes,
                    )
                else:  # If the object is a file
                    current_download_size_in_bytes += Byte(hcp_object["Size"])
                    if (
                        current_download_size_in_bytes
                        >= download_limit_in_bytes
                        and use_download_limit
                    ):
                        msg = (
                            "The download limit was reached when downloading"
                            " files"
                        )
                        raise DownloadLimitReachedError(msg)
                    self.download_file(
                        hcp_object["Key"],
                        p.as_posix(),
                        show_progress_bar=show_progress_bar,
                    )
        else:
            raise NotADirectoryError(
                local_folder_path + " is not a directory",
            )

    class UploadMode(Enum):
        STANDARD = "standard"
        SIMPLE = "simple"
        EQUAL_PARTS = "equal_parts"

    def upload_file(
        self,
        local_file_path: str,
        key: str = "",
        show_progress_bar: bool = True,
        upload_mode: UploadMode = UploadMode.STANDARD,
        equal_parts: int = 5,
    ) -> None:
        r"""
        Upload one file to the mounted bucket.

        :param local_file_path: Path to the file to be uploaded
        :param key:
            An optional new name for the file object on the bucket.
            Defaults to the same name as the file
        :param show_progress_bar:
            Boolean choice of displaying a progress bar.
        :param upload_mode:
            The upload mode of the transfer.
        :param equal_parts:
            The number of equal parts that each file should be divided into when
            using the HCPHandler.UploadMode.EQUAL_PARTS mode. Default is 5
        :raises FileNotFoundError: If ``path`` does not exist
        :raises UnallowedCharacterError: If the \"\\\" is used in the file path
        :raises ObjectAlreadyExistError:
            If the object already exist on the mounted bucket
        """
        raise_path_error(local_file_path)

        if not key:
            file_name = Path(local_file_path).name
            key = file_name

        if "\\" in local_file_path:
            msg = 'The "\\" character is not allowed in the file path'
            raise UnallowedCharacterError(msg)

        if self.object_exists(key):
            msg = 'The object "' + key + '" already exist in the mounted bucket'
            raise ObjectAlreadyExistError(msg)

        file_size: int = Path(local_file_path).stat().st_size

        match upload_mode:
            case HCPHandler.UploadMode.STANDARD:
                config = self.transfer_config
            case HCPHandler.UploadMode.SIMPLE:
                config = TransferConfig(multipart_chunksize=file_size)
            case HCPHandler.UploadMode.EQUAL_PARTS:
                config = TransferConfig(
                    multipart_chunksize=round(file_size / equal_parts),
                )

        progress_bar_handler(
            show_progress_bar,
            file_size,
            key,
            self.s3_client.upload_file,
            {
                "Filename": local_file_path,
                "Key": key,
                "Bucket": self._get_mounted_bucket(),
                "Config": config,
            },
        )

    def upload_folder(
        self,
        local_folder_path: str,
        key: str = "",
        show_progress_bar: bool = True,
        upload_mode: UploadMode = UploadMode.STANDARD,
        equal_parts: int = 5,
    ) -> None:
        r"""
        Upload the contents of a folder to the mounted bucket.

        :param local_folder_path: Path to the folder to be uploaded

        :param key:
            An optional new name for the folder path on the bucket. Defaults to
            the same name as the local folder path

        :param show_progress_bar:
            Boolean choice of displaying a progress bar.

        :param upload_mode:
            The upload mode of the transfer is any of the following:
                HCPHandler.UploadMode.STANDARD,
                HCPHandler.UploadMode.SIMPLE,
                HCPHandler.UploadMode.EQUAL_PARTS\n

        :param equal_parts:
            The number of equal parts that each file should be divided into when
            using the HCPHandler.UploadMode.EQUAL_PARTS mode. Default is 5

        :raises FileNotFoundError: If ``path`` does not exist
        """
        raise_path_error(local_folder_path)

        # Should not ever need to recurse 4000 times but you never know :P
        setrecursionlimit(4000)

        files_and_folders = Path(local_folder_path).iterdir()

        for file_or_folder in files_and_folders:
            if file_or_folder.is_dir():
                self.upload_folder(
                    str(file_or_folder),
                    str(Path(key) / file_or_folder.name),
                    show_progress_bar=show_progress_bar,
                    upload_mode=upload_mode,
                    equal_parts=equal_parts,
                )
            else:
                self.upload_file(
                    str(file_or_folder),
                    str(Path(key) / file_or_folder.name),
                    show_progress_bar=show_progress_bar,
                    upload_mode=upload_mode,
                    equal_parts=equal_parts,
                )

    def delete_objects(self, keys: list[str]) -> str:
        """
        Delete a list of objects on the mounted bucket.

        :param keys: List of object names to be deleted

        :raises IsFolderObjectError: If the provided object is a folder object

        :return: The result of the deletion
        """
        object_list = []
        does_not_exist = []
        for key in keys:
            if self.object_exists(key):
                self.raise_error_if_object_is_folder(key)
                object_list.append({"Key": key})
            else:
                does_not_exist.append(key)

        result = ""
        if object_list:
            deletion_dict = DeleteTypeDef({"Objects": object_list})
            response = self.s3_client.delete_objects(
                Bucket=self._get_mounted_bucket(),
                Delete=deletion_dict,
            )

            delete_object_response_code_handler(response)

            deleted_files: list = [d.get("Key") for d in response["Deleted"]]
            result += "The following was successfully deleted: \n" + "\n".join(
                deleted_files,
            )

        if does_not_exist:
            result += (
                "The following could not be deleted because they didn't "
                "exist:\n" + "\n".join(does_not_exist)
            )

        return result

    def delete_object(self, key: str) -> str:
        """
        Delete a single object in the mounted bucket.

        :param key: The object to be deleted

        :raises IsFolderObjectError: If the provided object is a folder object

        :return: The result of the deletion
        """
        return self.delete_objects([key])

    def delete_folder(self, key: str) -> str:
        """
        Delete a folder of objects in the mounted bucket.
        If there are subfolders, a :py:exc:`SubfolderException` is raised

        :param key: The folder of objects to be deleted

        :raises ObjectDoesNotExistError: If an object does not exist

        :raises SubfolderError: If there are subfolders

        :return: The result of the deletion
        """  # noqa: D400, D415
        self.raise_error_if_object_is_file(key)

        objects: list[dict[str, Any]] = list(
            self.list_objects(
                key,
                output_mode=HCPHandler.ListObjectsOutputMode.MINIMAL,
            ),
        )

        # If the folder object is empty, delete the object itself. Since
        # `delete_objects` was only made for file objects in mind then
        if not objects:
            result = '"' + key + '"' + " was deleted"
        else:
            for hcp_object in objects:
                if not hcp_object["IsFile"]:
                    raise SubfolderError(
                        'There is at least one subfolder in "'
                        + key
                        + '". Please remove all subfolders before deleting "'
                        + key
                        + '" itself',
                    )

            result = self.delete_objects([obj["Key"] for obj in objects])

        # Delete the folder object itself separately
        self.s3_client.delete_object(
            Bucket=self._get_mounted_bucket(),
            Key=key,
        )

        return result

    def copy_file(
        self,
        source_key: str,
        destination_key: str,
        destination_bucket: str = "",
        show_progress_bar: bool = True,
    ) -> None:
        """
        Copy a file object within the HCP.

        :param source_key: The key to the object to be copied

        :param destination_key: The key to where the object will be copied to

        :param destination_bucket: The destination bucket
        """
        self.raise_error_if_object_is_folder(source_key)
        file_size: int = self.get_object_metadata(source_key)["ContentLength"]
        progress_bar_handler(
            show_progress_bar,
            file_size,
            source_key,
            self.s3_client.copy,
            {
                "Key": destination_key,
                "Bucket": destination_bucket or self._get_mounted_bucket(),
                "CopySource": {
                    "Bucket": self._get_mounted_bucket(),
                    "Key": source_key,
                },
            },
        )

    @_add_deprecation_in_doc_string(_MOVE_FILE_DEP_MSG, "v5.7.0")
    @deprecated(_MOVE_FILE_DEP_MSG)
    def move_file(
        self,
        source_key: str,  # noqa: ARG002
        destination_key: str,  # noqa: ARG002
        destination_bucket: str = "",  # noqa: ARG002
    ) -> None:
        """
        Move a file ``source_key`` to ``destination_key``.

        :param source_key: The key to the object to be moved

        :param destination_key: The key to where the object will be moved to

        :param destination_bucket:
            The destination bucket, defaults to the mounted bucket
        """
        msg = (
            "`move_file` has been deprecated since v5.7.0 and is therefore "
            "unusable: \n" + _MOVE_FILE_DEP_MSG
        )
        raise DeprecationWarning(msg)

    # ---------------------------- Search methods ----------------------------

    @staticmethod
    def _escape_lucene_search(search_string: str) -> str:
        """
        Escape characters with a special meaning in Lucene queries.

        :param search_string: String to escape

        :return: Escaped search string
        """
        pattern = re.compile(r'(?:&&|\|\||[+\-!(){}\[\]^"~*?:=\\/|&])')
        return pattern.sub(
            lambda match: "".join("\\" + c for c in match.group(0)),
            search_string,
        )

    def _build_mqe_query(
        self,
        search_string: str,
        offset: int,
        count: int,
    ) -> bytes:
        """
        Build an XML request for the HCP Metadata Query Engine.

        :param search_string: String to search for in object paths
        :param offset: Zero-based result offset
        :param count: Number of results to request

        :return: XML request body
        """
        root = ET.Element("queryRequest")
        obj = ET.SubElement(root, "object")

        escaped_search = self._escape_lucene_search(search_string)

        ET.SubElement(obj, "query").text = (
            "+objectPath:(/*"
            + escaped_search
            + "*) +namespace:"
            + str(self._get_mounted_bucket())
            + "."
            + str(self.tenant)
        )
        ET.SubElement(obj, "sort").text = "objectPath+asc"
        ET.SubElement(obj, "count").text = str(count)
        ET.SubElement(obj, "offset").text = str(offset)
        ET.SubElement(
            obj, "objectProperties"
        ).text = "objectPath,size,changeTimeString"

        return ET.tostring(
            root,
            encoding="utf-8",
            xml_declaration=False,
        )

    def mqe_search_in_bucket(
        self,
        search_string: str,
        page_size: int = 1000,
    ) -> Generator[dict[str, Any], Any]:
        """
        Search the mounted bucket using the HCP Metadata Query Engine.

        This method uses the HCP built-in metadata index instead of listing and
        searching objects locally.

        :param search_string: Substring to search for in object paths
        :param page_size:
            Number of search results requested from HCP at a time.
            Defaults to 1000

        :raises NoBucketMountedError: If no bucket is mounted
        :raises HTTPError:
            If the HCP Metadata Query Engine request returns an unsuccessful
            HTTP status code

        :yield: Matching HCP objects
        """
        if not search_string:
            return

        offset = 0
        endpoint = self.endpoint + "/query"
        headers = {
            "Content-Type": "application/xml",
            "Accept": "application/json",
            "Authorization": "HCP " + self.token,
        }

        while True:
            query = self._build_mqe_query(
                search_string,
                offset,
                page_size,
            )

            response = post(
                endpoint,
                data=query,
                headers=headers,
                verify=self.use_ssl,
                timeout=60,
            )
            response.raise_for_status()

            query_result: MQE_QueryResult = response.json().get(
                "queryResult", {}
            )
            result_set = query_result.get("resultSet", [])

            for result in result_set:
                object_path = unquote(
                    result.get("objectPath", "")
                ).removeprefix("/")

                if search_string in object_path:
                    yield {
                        "Key": object_path,
                        "Size": result.get("size", ""),
                        "LastModified": result.get("changeTimeString", ""),
                    }

            result_count = len(result_set)
            offset += result_count

            total_results = query_result.get("status", {}).get(
                "totalResults",
                offset,
            )

            if not result_count or offset >= total_results:
                break

    # ---------------------------- ACL methods ----------------------------

    def get_object_acl(self, key: str) -> GetObjectAclOutputTypeDef:
        """
        Get the object Access Control List (ACL).

        :param key: The name of the object

        :return: Return the ACL in the shape of a dictionary
        """
        return self.s3_client.get_object_acl(
            Bucket=self._get_mounted_bucket(),
            Key=key,
        )

    def get_bucket_acl(self) -> GetBucketAclOutputTypeDef:
        """
        Get the bucket Access Control List (ACL).

        :return: Return the ACL in the shape of a dictionary
        """
        return self.s3_client.get_bucket_acl(
            Bucket=self._get_mounted_bucket(),
        )

    def modify_single_object_acl(
        self,
        key: str,
        user_ID: str,
        permission: str,
    ) -> None:
        r"""
        Modify permissions for a user in the Access Control List (ACL) for one
        object.

        :param key: The name of the object

        :param user_ID: The user name. Can either be the DisplayName or user_ID

        :param permission:
            What permission to be set. Valid options are:

            * FULL_CONTROL
            * WRITE
            * WRITE_ACP
            * READ
            * READ_ACP
        """
        self.s3_client.put_object_acl(
            Bucket=self._get_mounted_bucket(),
            Key=key,
            AccessControlPolicy=create_access_control_policy(
                {user_ID: permission},
            ),
        )

    def modify_single_bucket_acl(self, user_ID: str, permission: str) -> None:
        r"""
        Modify permissions for a user in the Access Control List (ACL) for the
        mounted bucket.

        :param user_ID: The user name. Can either be the DisplayName or user_ID
        :type user_ID: str

        :param permission:
            What permission to be set. Valid options are:

            * FULL_CONTROL
            * WRITE
            * WRITE_ACP
            * READ
            * READ_ACP
        """
        self.s3_client.put_bucket_acl(
            Bucket=self._get_mounted_bucket(),
            AccessControlPolicy=create_access_control_policy(
                {user_ID: permission},
            ),
        )

    def modify_object_acl(
        self,
        key_user_ID_permissions: dict[str, dict[str, str]],
    ) -> None:
        r"""
        Modifies  permissions to multiple objects, see below.

        In order to add permissions for multiple objects, we make use of a
        dictionary of a dictionary:
        :py:obj:`key_user_ID_permissions = {key : {user_ID : permission}}`.
        So for every object (key), we set the permissions for every user ID for
        that object.

        :param key_user_ID_permissions:
            The dictionary containing object name and user_id-permission
            dictionary
        """
        for key, user_ID_permissions in key_user_ID_permissions.items():
            self.s3_client.put_object_acl(
                Bucket=self._get_mounted_bucket(),
                Key=key,
                AccessControlPolicy=create_access_control_policy(
                    user_ID_permissions,
                ),
            )

    def modify_bucket_acl(self, user_ID_permissions: dict[str, str]) -> None:
        """
        Modify permissions for multiple users for the mounted bucket.

        :param user_ID_permissions:
            The dictionary containing the user name and the corresponding
            permission to be set to that user
        """
        self.s3_client.put_bucket_acl(
            Bucket=self._get_mounted_bucket(),
            AccessControlPolicy=create_access_control_policy(
                user_ID_permissions,
            ),
        )
