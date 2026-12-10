class DanbooruUnavailable(Exception):
    """Danbooru could not be reached or answered with an error.

    The message is only the underlying exception's type name, so logs never carry request details.
    A genuinely empty answer is not an error; gateways return an empty list for it.
    """


class DuplicateListName(Exception):
    """A Tag list with that name already exists."""


class SimilarTagsUnavailable(Exception):
    """Similar Tags come from the local Tag Database, which is not downloaded (or not updated) yet (ADR 0013)."""


class RelatedTagsOffline(Exception):
    """Related Tags are Danbooru's live statistics, which the offline Tag Database does not have (ADR 0011)."""
