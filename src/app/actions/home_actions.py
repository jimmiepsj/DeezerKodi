"""Defines generic app actions"""

from app.actions.base_actions import BaseActions
from app.views.base_view import BaseView


class HomeActions(BaseActions):
    """
    Holds generic app actions
    """

    @classmethod
    def index(cls):
        """
        Returns the main menu of the application.
        """
        addon_path = cls.app.args().get('path')
        icons = addon_path + '/resources/icons'

        items = [
            BaseView({'path': '/family'}, 'Family', True)
            .set_icon(icons + '/artists.png'),
            BaseView({'path': '/personal'}, 'Personal', True)
            .set_icon(addon_path + '/resources/icon.png'),
            BaseView({'path': '/search'}, 'Search', True)
            .set_icon(icons + '/search.png')
        ]

        return items
