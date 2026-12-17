# -------------- Parsing exceptions --------------


class NotAValidTenantError(Exception):
    """
    The given tenant name is not valid.
    """


class UnableToParseEndpointError(Exception):
    """
    The given endpoint URL was not correctly parsed.
    """


# -------------- MAPI request exceptions --------------
class BadRequestError(Exception):
    """
    The given request was not accepted when making a MAPI request (400).
    """


class NotSufficientPermissionsError(Exception):
    """
    The given permissions were not sufficient when making a MAPI request (403).
    """


class NotFoundError(Exception):
    """
    The given request path was not found when making a MAPI request (404).
    """


class IncorrectPostDataError(Exception):
    """
    The given request POST data is not correct.
    """


# -------------- Operation response exceptions --------------
class MetadataCouldNotBeFoundError(Exception):
    """
    The response metadata could not be found.
    """


class OperationNotPermittedError(Exception):
    """
    The user is not permitted to do that operation on this bucket (403).
    """


class NoStatusCodeSuppliedError(Exception):
    """
    `HTTPStatusCode` in the response metadata was not supplied.
    """


class UnknownStatusCodeError(Exception):
    """
    The status code recieved is not known.
    """


# -------------- Bucket exceptions --------------
class NoBucketMountedError(Exception):
    """
    No bucket has been mounted before using a method that require it.
    """


class BucketNotFoundError(Exception):
    """
    The bucket could not be found.
    """


class BucketForbiddenError(Exception):
    """
    The credentials used do not have permission to reach this bucket.
    """


class UnknownBucketError(Exception):
    """
    An unknown error when connecting to the bucket occurred.
    """


# -------------- Bucket object exceptions --------------


class ObjectAlreadyExistError(Exception):
    """
    The object already exist on the mounted bucket.
    """


class ObjectDoesNotExistError(Exception):
    """
    The object does not exist on the mounted bucket.
    """


class IsFolderObjectError(Exception):
    """
    The object on the mounted bucket is a folder.
    """


class IsFileObjectError(Exception):
    """
    The object on the mounted bucket is a file.
    """


class SubfolderError(Exception):
    """
    There is at least one subfolder in the given path on the mounted bucket.
    """


class DownloadLimitReachedError(Exception):
    """
    Download limit was reached while downloading file objects from the
    mounted bucket.
    """


# -------------- File system exceptions --------------


class UnallowedCharacterError(Exception):
    """
    A character that is not allowed was used.
    """
