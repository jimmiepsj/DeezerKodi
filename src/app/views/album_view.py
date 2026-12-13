from app.views.base_view import BaseView


class AlbumView(BaseView):
    """Defines a viewable album"""

    def __init__(self, data):
        BaseView.__init__(self, {'path': '/albums/{}'.format(data['id'])}, data['title'], True)
        cover_big = data.get('cover_big')
        self.set_art({
            'thumb': cover_big,
            'icon': data.get('cover_small'),
            'fanart': data.get('cover_xl') or cover_big,
        })
