# Copyright (C) 2026 Sartography
#
# This file is part of SpiffWorkflow.
#
# SpiffWorkflow is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3.0 of the License, or (at your option) any later version.
#
# SpiffWorkflow is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public
# License along with this library; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA
# 02110-1301  USA


class CodeModule:
    """A named Python code module attached to a BpmnProcessSpec.

    Code modules are compiled once and their exports (functions, classes,
    constants) are made available to all task scripts within the process.

    Attributes:
        module_id: unique identifier within the process (used in BPMN XML)
        name: human-readable name
        code: inline Python source code (None when code is stored externally)
        language: the scripting language, defaults to 'python'
    """

    def __init__(self, module_id, name=None, code=None, language='python'):
        self.module_id = module_id
        self.name = name or module_id
        self.code = code
        self.language = language
