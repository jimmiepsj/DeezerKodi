from datetime import datetime

from app.views.base_view import BaseView


class TrackView(BaseView):
    """
    Defines a viewable track in Kodi
    A track has a duration, artist, album, cover, etc
    """

    def __init__(self, data):
        BaseView.__init__(
            self,
            {'path': '/tracks/{}/play'.format(data['id'])},
            data['title'],
            False
        )

        album = data.get('album') or {}
        cover_big = album.get('cover_big')
        artist_name = (data.get('artist') or {}).get('name') or ''
        title = data.get('title') or ''
        album_title = album.get('title') or ''
        duration = data.get('duration')

        if hasattr(self._item, 'getMusicInfoTag'):
            music_tag = self._item.getMusicInfoTag()
            if duration is not None:
                music_tag.setDuration(int(duration))
            if album_title:
                music_tag.setAlbum(album_title)
            if artist_name:
                if hasattr(music_tag, 'setArtists'):
                    music_tag.setArtists([artist_name])
                else:
                    music_tag.setArtist(artist_name)
            if title:
                music_tag.setTitle(title)
            if isinstance(data.get('time_add'), (int, float)):
                music_tag.setReleaseDate(datetime.fromtimestamp(data.get('time_add')).strftime("%Y-%m-%d"))
            music_tag.setMediaType('song')
        else:
            date = None
            if isinstance(data.get('time_add'), (int, float)):
                date = datetime.fromtimestamp(data.get('time_add')).strftime("%d.%m.%Y")

            info = {
                'album': album_title,
                'artist': artist_name,
                'title': title,
                'mediatype': 'song'
            }
            if duration is not None:
                info['duration'] = duration
            if date:
                info['date'] = date
            self._item.setInfo('music', info)
        self.set_art({
            'thumb': cover_big,
            'icon': album.get('cover_small'),
            'fanart': album.get('cover_xl') or cover_big,
        })
        self._item.setProperty('IsPlayable', 'true')
