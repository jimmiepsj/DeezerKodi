from app.views.base_view import BaseView


class PlaylistView(BaseView):
    """Represents a playlist displayable by Kodi"""

    def __init__(self, data):
        BaseView.__init__(self, {'path': '/playlists/{}'.format(data['id'])}, data['title'], True)
        pic_big = data.get('picture_big')
        self.set_art({
            'thumb': pic_big,
            'icon': data.get('picture_small'),
            'fanart': data.get('picture_xl') or pic_big,
        })
