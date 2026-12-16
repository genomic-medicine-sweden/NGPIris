from typing import TYPE_CHECKING, Generator

from icecream import ic

from NGPIris import HCPHandler

if TYPE_CHECKING:
    from NGPIris.hcp.types import Bucket, FileObject, FolderObject

hcp_h = HCPHandler("credentials.json")

buckets: list[Bucket] = hcp_h.list_buckets()

objects: list[FileObject | FolderObject] = list(hcp_h.list_objects())

ic(buckets, objects)
