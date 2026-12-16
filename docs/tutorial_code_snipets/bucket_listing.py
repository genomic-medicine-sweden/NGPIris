from typing import TYPE_CHECKING

from icecream import ic

from NGPIris import HCPHandler

if TYPE_CHECKING:
    from NGPIris.hcp.types import Bucket

hcp_h = HCPHandler("credentials.json")

buckets: list[Bucket] = hcp_h.list_buckets()

ic(buckets)
