import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click
from bitmath import SI, Byte, TiB
from boto3 import set_stream_logger
from tabulate import tabulate

from NGPIris.hcp import HCPHandler

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from click.core import Context

    from NGPIris.hcp.types import FileObject, FolderObject


def add_trailing_slash(path: str) -> str:
    """
    Add a trailing slash ("/") to `path`.

    :param path: Arbitrary string

    :return: Arbitrary string with `"/"` at the end
    """
    if not path.endswith("/"):
        path += "/"
    return path


def create_HCPHandler(context: Context) -> HCPHandler:
    """
    Returns a `HCPHandler` based on the given command `context`.

    :param context: The `click` context from the entered command

    :return: An `HCPHandler` instance based on the given command `context`
    """
    if context.parent:
        parent_context = context.parent
    else:
        # Should never happen
        click.echo(
            (
                "Something went wrong with the subcommand and parent"
                "command relation"
            ),
            err=True,
        )
        sys.exit(1)

    credentials: str | None = parent_context.params.get("credentials")

    if credentials:
        hcp_credentials = credentials
    elif os.environ.get("NGPIRIS_CREDENTIALS_PATH", None):
        hcp_credentials = os.environ["NGPIRIS_CREDENTIALS_PATH"]
    else:
        endpoint: str = click.prompt(
            "Please enter your tenant endpoint",
        )

        aws_access_key_id: str = click.prompt(
            (
                "Please enter your base64 hashed username "
                "(a.k.a aws_access_key_id)"
            ),
        )

        aws_secret_access_key: str = click.prompt(
            (
                "Please enter your md5 hashed password "
                "(a.k.a aws_secret_access_key)"
            ),
            hide_input=True,
            confirmation_prompt=True,
        )

        hcp_credentials = {
            "endpoint": endpoint,
            "aws_access_key_id": aws_access_key_id,
            "aws_secret_access_key": aws_secret_access_key,
        }

    debug: bool | None = parent_context.params.get("debug")
    transfer_config: str | None = parent_context.params.get("transfer_config")
    if transfer_config:
        hcp_h = HCPHandler(hcp_credentials, custom_config_path=transfer_config)
    else:
        hcp_h = HCPHandler(hcp_credentials)

    if debug:
        set_stream_logger(name="")
        click.echo(hcp_h.UPLOAD_TRANSFER_CONFIG.__dict__)
        click.echo(hcp_h.DOWNLOAD_TRANSFER_CONFIG.__dict__)

    return hcp_h


def ensure_destination_dir(destination: str) -> Path:
    """
    Ensure that `destination` exists and return it as a `Path`.
    """
    dest_path = Path(destination)
    dest_path.mkdir(parents=True, exist_ok=True)
    return dest_path


def prompt_large_download() -> None:
    """
    Prompt for large downloads.
    """
    if not click.confirm(
        "WARNING: You are about to download more than 1 TB of data. "
        "Is this your intention?"
    ):
        sys.exit("\nAborting download")


def download_folder(
    source: str, destination_path: Path, ignore_warning: bool, hcp_h: HCPHandler
) -> None:
    """
    Helper function to `download` command for downloading a folder.
    """
    prefix = "" if source == "/" else source

    cumulative_download_size = Byte(0)
    if not ignore_warning:
        click.echo("Computing download size...")
        for hcp_object in hcp_h.list_objects(prefix):
            if hcp_object["IsFile"] is True:
                cumulative_download_size += Byte(hcp_object["Size"])
                if cumulative_download_size >= TiB(1):
                    prompt_large_download()

    hcp_h.download_folder(
        prefix, destination_path.as_posix(), show_progress_bar=True
    )


def download_file(
    file: FileObject,
    destination_path: Path,
    ignore_warning: bool,
    force: bool,
    download_file: Callable,
) -> None:
    """
    Helper function to `download` for downloading a file.
    """
    source = file["Key"]
    check_size_and_ignore_warning_flag = (Byte(file["Size"]) >= TiB(1)) and (
        not ignore_warning
    )
    if check_size_and_ignore_warning_flag:
        prompt_large_download()

    downloaded_source = Path(destination_path) / Path(source).name
    if downloaded_source.exists() and not force:
        sys.exit(
            "Object already exists. If you wish to overwrite the existing file,"
            " use the -f / --force option"
        )
    download_file(source, downloaded_source.as_posix(), True)


def format_object_sizes(
    objects: Generator[FolderObject | FileObject, Any],
) -> Generator[dict[str, object], Any]:
    """
    Format object sizes into human-readable SI units for CLI output.

    :param objects: Generator of objects with size metadata

    :yield: Objects with formatted sizes
    """
    for obj in objects:
        output_obj = dict(obj)
        if obj["IsFile"] is True:
            output_obj["Size"] = str(Byte(obj["Size"]).best_prefix(system=SI))
        yield output_obj


def render_objects_table(
    table_data: Generator[dict[str, Any], Any],
    batch_size: int,
) -> None:
    """
    Helper function for lazily displaying objects in a table with a given batch
    size.
    """
    rows = []
    positive_batch_size = batch_size > 0
    for row in table_data:
        rows.append(row)
        if positive_batch_size and (
            not len(rows) % batch_size
        ):  # Check if `len(rows)` is a multiple of `batch_size`
            click.echo(tabulate(rows, headers="keys"))
            click.echo(
                "(Press any key to get more rows or ctrl+c to abort...)",
                nl=False,
            )
            click.getchar()
            click.clear()
    click.echo(tabulate(rows, headers="keys"))


def list_file_objects(
    list_objects: Generator[FolderObject | FileObject, Any],
) -> Generator[FileObject, Any]:
    """
    Filter generator for :py:meth:`HCPHandler.list_objects` for only getting
    files.
    """
    for obj in list_objects:
        if obj["IsFile"] is True:
            yield obj
