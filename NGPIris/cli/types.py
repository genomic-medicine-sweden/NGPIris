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
