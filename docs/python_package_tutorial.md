# The NGPIris Python package tutorial

:::{important}
This tutorial was written for version v5.7.0
:::

## Introduction

Welcome to the {py:mod}`NGPIris` Python package tutorial!

In this tutorial, we will describe some ways of using {py:mod}`NGPIris` two primary classes: {py:class}`~NGPIris.HCPHandler` and {py:class}`~NGPIris.HCIHandler`. We will show you how to take advantage of the [type safety](https://en.wikipedia.org/wiki/Type_safety) that {py:mod}`NGPIris` implements in its classes, methods and other implementations.

:::{tip}
This tutorial will feature code examples and, for your convenience, we will also include a dropdown box containing datatypes and class information that are relevant for each example. For the full documentation, see [](package_docs).
:::

## {term}`NGPr`/{term}`HCP` examples and best practices

When working with the {term}`NGPr` using {py:mod}`NGPIris`, we will use the {py:class}`~NGPIris.HCPHandler` class. The constructor for {py:class}`~NGPIris.HCPHandler` has one required argument called {py:obj}`credentials`. This argument can either be a file path as a {py:type}`str` or the {term}`NGPr` credentials as a {py:type}`dict[str, str]`. In our examples that follow, we will be passing the credentials path as a {py:type}`str`.

(parse-creds)=

### Parsing credentials

In order to check that our credentials are successfully parsed, the following code snippet should not raise any errors when run:

:::{code} python
from NGPIris import HCPHandler

hcp_h = HCPHandler("path/to/credentials.json")
:::

:::{dropdown} Show datatypes and classes
:animate: fade-in-slide-down
:icon: code
:color: primary

```{eval-rst}
.. autoclass:: NGPIris.HCPHandler
  :no-index:
  :no-index-entry:
```

:::

### Listing buckets and objects

After [making sure that our credentials are correct](#parse-creds), the next step is to see what buckets are available to us and also what they contain.

:::{note}
In the tutorial, we use {py:func}`~icecream.ic` from the {py:mod}`icecream` package for making the output more readable. The package is included in the `dev` dependency group:

```sh
uv sync --dev
```

If you prefer, you can always substitute the use of {py:func}`~icecream.ic` to alternatives like {py:func}`print` or {py:func}`~pprint.pprint`.

:::

```{literalinclude} tutorial_code_snipets/bucket_listing.py

```

:::{dropdown} Show datatypes and classes
:animate: fade-in-slide-down
:icon: code
:color: primary

```{eval-rst}
.. autoclass:: NGPIris.HCPHandler
  :no-index:
  :no-index-entry:

.. automethod:: NGPIris.HCPHandler.list_buckets
  :no-index:
  :no-index-entry:
```

:::

---

After identifying what buckets we have access to, we can now list the contents of one of those buckets.

```{literalinclude} tutorial_code_snipets/object_listing.py

```

:::{dropdown} Show datatypes and classes
:animate: fade-in-slide-down
:icon: code
:color: primary

```{eval-rst}
.. autoclass:: NGPIris.HCPHandler
  :no-index:
  :no-index-entry:

.. automethod:: NGPIris.HCPHandler.mount_bucket
  :no-index:
  :no-index-entry:

.. automethod:: NGPIris.HCPHandler.list_objects
  :no-index:
  :no-index-entry:
```

:::

Note that {py:meth}`~NGPIris.HCPHandler.list_objects` takes an optional parameter {py:obj}`path_key` with the "root" of the bucket being the default value. Use this parameter for getting objects in sub-folders.

---

## {term}`NGPi`/{term}`HCI` examples and best practices

:::{code} python
from NGPIris import HCIHandler

hci_h = HCIHandler("path/to/credentials.json")
:::

:::{dropdown} Show datatypes and classes
:animate: fade-in-slide-down
:icon: code
:color: primary

```{eval-rst}
.. autoclass:: NGPIris.HCIHandler
  :no-index:
  :no-index-entry:
```

:::
