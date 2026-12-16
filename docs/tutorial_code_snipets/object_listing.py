from typing import TYPE_CHECKING

from icecream import ic

from NGPIris import HCPHandler

if TYPE_CHECKING:
    from NGPIris.hcp.types import FileObject, FolderObject

hcp_h = HCPHandler("credentials.json")

hcp_h.mount_bucket(
    "my_bucket"  # Note: replace `my_bucket` with the name of a known bucket
)

objects: list[FileObject | FolderObject] = list(hcp_h.list_objects())

ic(objects)
