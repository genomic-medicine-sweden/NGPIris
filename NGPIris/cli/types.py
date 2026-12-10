from enum import Enum

from click import Choice, Tuple


class TupleWithChoice(Tuple):
    """
    Subclass for printing choices when in a :py:class:`click.Tuple`, like
    ``(int, click.Choice(["GB", "TB"]))``.
    """

    @property
    def name(self) -> str:
        """
        Method for printing the type in places like ``--help``.
        """
        tys: list[str] = []
        for ty in self.types:
            if ty.name == "choice" and isinstance(ty, Choice):
                ty_str = "[" + "|".join(ty.choices) + "]"
                tys.append(ty_str)
            else:
                tys.append(ty.name)
        return "<" + " ".join(tys) + ">"


class ListBucketsOutputMode(Enum):
    """
    :py:class:`Enum` class for each possible way to output the bucket
    information in the CLI.
    """

    FULL = "full"
    EXTENDED = "extended"
    SIMPLE = "simple"
    MINIMAL = "minimal"
    BUCKET_ONLY = "bucket_only"

    def field_order(self) -> list[str]:
        """
        Get the order in which the information should be printed.
        """
        output_mode = self.name
        match output_mode:
            case "FULL":
                # If the list is empty, we should treat it saying
                # "there is no particular order for this output mode"
                field_order = []

            case "EXTENDED":
                field_order = [
                    "Name",
                    "Ingested volume",
                    "Storage capacity used",
                    "Hard quota",
                    "Storage capacity used (%)",
                    "Soft quota (%)",
                    "Object count",
                    "Owner",
                    "Description",
                ]

            case "SIMPLE":
                field_order = [
                    "Name",
                    "Storage capacity used",
                    "Hard quota",
                    "Storage capacity used (%)",
                    "Owner",
                    "Description",
                ]

            case "MINIMAL":
                field_order = [
                    "Name",
                    "Storage capacity used (%)",
                    "Object count",
                ]

            case "BUCKET_ONLY":
                field_order = ["Name"]

        return field_order


class ListObjectsOutputMode(Enum):
    FULL = "full"
    SIMPLE = "simple"
    MINIMAL = "minimal"

    def object_fields(self):
        output_mode = self.name
        match output_mode:
            case "FULL":
                pass
            case "SIMPLE":
                pass
            case "MINIMAL":
                pass


#         match output_mode:
#             case HCPHandler.ListObjectsOutputMode.MINIMAL:
#                 return base
#
#             case HCPHandler.ListObjectsOutputMode.SIMPLE:
#                 return base | {
#                     "LastModified": object_metadata["LastModified"],
#                     "Size": object_metadata.get("Size", ""),
#                 }
#
#             case HCPHandler.ListObjectsOutputMode.EXTENDED:
#                 return base | {
#                     "LastModified": object_metadata.get("LastModified", ""),
#                     "Size": object_metadata.get("Size", ""),
#                     "ETag": object_metadata.get("ETag", ""),
#                 }
