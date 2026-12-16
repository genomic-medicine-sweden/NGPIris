# Configuration file for the Sphinx documentation builder.
#
# ruff: noqa: ERA001
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

from importlib import import_module
from pathlib import Path
from tomllib import load

from botocore.exceptions import ClientError

with Path("../pyproject.toml").open("rb") as f:
    pyproject = load(f)
    project_name: str = pyproject["project"]["name"]
    authors: list[str] = [
        author["name"] for author in pyproject["project"]["authors"]
    ]
    project_version: str = pyproject["project"]["version"]

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = project_name
author = ", ".join(authors)
version = project_version

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "sphinx_click",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx_autodoc_typehints",
    "sphinx.ext.intersphinx",
    "sphinx.ext.viewcode",
    "sphinx.ext.todo",
    "myst_parser",
    "sphinx_design",
    "sphinx_copybutton",
    "sphinx_codeautolink",
]

myst_enable_extensions = [
    "alert",
    "colon_fence",
]

suppress_warnings = ["docutils"]

source_suffix = {
    ".rst": "restructuredtext",
    ".md": "markdown",
}


intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "boto3": (
        "https://docs.aws.amazon.com/boto3/latest/",
        None,
    ),
    "botocore": ("https://docs.aws.amazon.com/botocore/latest/", None),
    "bitmath": ("https://bitmath.readthedocs.io/en/latest/", None),
    "requests": ("https://requests.readthedocs.io/en/latest/", None),
    "typing-extensions": (
        "https://typing-extensions.readthedocs.io/en/latest/",
        None,
    ),
}

intersphinx_disabled_reftypes = ["*"]


templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

language = "en"

toc_object_entries_show_parents = "hide"

# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "shibuya"
html_static_path = ["_static"]
html_logo = html_favicon = "_static/gms.png"

# -- Options for autodoc_typehints ---------------------------------------------

typehints_document_rtype_none = True
typehints_defaults = "comma"
typehints_use_signature = True
typehints_use_rtype = False


# -- Options for autodoc -------------------------------------------------

autodoc_typehints = "none"
autodoc_preserve_defaults = True
autodoc_member_order = "bysource"
autoclass_content = "init"
autodoc_use_legacy_class_based = True

# -- Options for todo extension ----------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/extensions/todo.html#configuration

todo_include_todos = True

# --

TYPE_CHECKING_IMPORTS = {
    "NGPIris.hcp.hcp": {
        "ClientError": "botocore.exceptions.ClientError",
        "Generator": "collections.abc.Generator",
    },
    "NGPIris.hcp.helpers": {
        "ClientError": "botocore.exceptions.ClientError",
    },
}


def resolve_type_checking_imports(app):
    for module_name, imports in TYPE_CHECKING_IMPORTS.items():
        module = import_module(module_name)

        for name, path in imports.items():
            source, attr = path.rsplit(".", 1)
            setattr(module, name, getattr(import_module(source), attr))


def setup(app):
    app.connect("builder-inited", resolve_type_checking_imports)
