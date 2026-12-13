from app.views.base_view import BaseView


class UserView(BaseView):
    """Defines a viewable user in Kodi"""

    def __init__(self, data):
        BaseView.__init__(self, {'path': '/family/{}'.format(data['id'])}, data['name'], True)
        pic_big = data.get('picture_big')
        if pic_big or data.get('picture_small') or data.get('picture_xl'):
            self.set_art({
                'thumb': pic_big,
                'icon': data.get('picture_small') or pic_big,
                'fanart': data.get('picture_xl') or pic_big,
            })
