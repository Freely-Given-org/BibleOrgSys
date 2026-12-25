#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# singleton.py
#   Last modified: 2026-12-25
#
# Taken from http://en.wikipedia.org/wiki/Singleton_pattern
#
# Can be used as a Python decorator in order to force a class to only ever have one instance
#
#       from BibleOrgSys.Misc.singleton import singleton
#
#       @singleton
#       class MyClass:
#           …
#
# The one instance can be pickled (e.g., inside a Bible object that's sent to another process),
#   and unpickling it gives the one instance in that process.

from importlib import import_module


def _getUnpickledSingleton( moduleName:str, className:str, state:dict ):
    """
    Get the only instance of the class when unpickling, and give it any saved data that it hasn't already loaded.
    """
    instance = getattr( import_module( moduleName ), className )()
    for name,value in state.items():
        if getattr( instance, name, None ) is None: setattr( instance, name, value )
    return instance
# end of _getUnpickledSingleton


def singleton(cls):
    # The class name now refers to the function below, so pickle can't find the class itself by its name
    cls.__reduce__ = lambda self: (_getUnpickledSingleton, (cls.__module__, cls.__qualname__, dict(self.__dict__)))
    instance_container = []
    def getinstance():
        if not len(instance_container):
            instance_container.append(cls())
        return instance_container[0]
    return getinstance

# end of singleton.py
