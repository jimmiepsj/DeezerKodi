from app.views.base_view import BaseView


class ArtistView(BaseView):
    """Displayable artist"""

    def __init__(self, data):
        BaseView.__init__(self, {'path': '/artists/{}'.format(data['id'])}, data['name'], True)
        pic_big = data.get('picture_big')
        self.set_art({
            'thumb': pic_big,
            'icon': data.get('picture_small'),
            'fanart': data.get('picture_xl') or pic_big,
        })
