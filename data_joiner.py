# -*- coding: utf-8 -*-
"""
GPX Farm Data Integrator - Plugin entry point
Author: Dave Gepalago
Fixed & Improved by: Claude (Anthropic)
"""

__author__ = 'Dave Gepalago'
__date__ = '2026-04-14'
__copyright__ = '(C) 2026 by Dave Gepalago'
__revision__ = '$Format:%H$'

import os
import sys
import inspect

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication
import processing

from .data_joiner_provider import GPXAutomationProvider

cmd_folder = os.path.split(inspect.getfile(inspect.currentframe()))[0]
if cmd_folder not in sys.path:
    sys.path.insert(0, cmd_folder)


class GPXAutomationPlugin(object):

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.action = None

    def initProcessing(self):
        self.provider = GPXAutomationProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.initProcessing()

        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        self.action = QAction(
            QIcon(icon_path),
            "GPX Farm Data Integrator",
            self.iface.mainWindow()
        )
        self.action.triggered.connect(self.run)
        self.action.setStatusTip("Launch the GPX Farm Data Integrator tool")

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&GPX Farm Data Integrator", self.action)

    def run(self):
        # FIX: provider ID must match what GPXAutomationProvider.id() returns
        processing.execAlgorithmDialog("DUGAutomationTools:gpx_farm_data_integrator", {})

    def unload(self):
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
        if self.action:
            self.iface.removePluginMenu("&GPX Farm Data Integrator", self.action)
            self.iface.removeToolBarIcon(self.action)
