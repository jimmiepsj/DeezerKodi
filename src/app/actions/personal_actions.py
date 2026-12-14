from app.actions.base_actions import BaseActions
from app.http import Api
from lib.helpers.logger import Logger
from app.views.album_view import AlbumView
from app.views.artist_view import ArtistView
from app.views.base_view import BaseView
from app.views.list_view import ListView
from app.views.playlist_view import PlaylistView
from app.views.track_view import TrackView


def _image(kind, picture, size=500):
    if not picture:
        return None
    return (
        'https://e-cdns-images.dzcdn.net/images/{}/{}/{}x{}-000000-80-0-0.jpg'
        .format(kind, picture, size, size)
    )


def _track(item):
    return {
        'id': item.get('SNG_ID'),
        'title': item.get('SNG_TITLE'),
        'duration': item.get('DURATION'),
        'artist': {'name': item.get('ART_NAME')},
        'album': {
            'title': item.get('ALB_TITLE'),
            'cover_small': _image('cover', item.get('ALB_PICTURE'), 56),
            'cover_big': _image('cover', item.get('ALB_PICTURE'), 500),
            'cover_xl': _image('cover', item.get('ALB_PICTURE'), 1000),
        },
    }


def _album(item):
    return {
        'id': item.get('ALB_ID'),
        'title': item.get('ALB_TITLE'),
        'cover_small': _image('cover', item.get('ALB_PICTURE'), 56),
        'cover_big': _image('cover', item.get('ALB_PICTURE'), 500),
        'cover_xl': _image('cover', item.get('ALB_PICTURE'), 1000),
    }


def _artist(item):
    return {
        'id': item.get('ART_ID'),
        'name': item.get('ART_NAME'),
        'picture_small': _image('artist', item.get('ART_PICTURE'), 56),
        'picture_big': _image('artist', item.get('ART_PICTURE'), 500),
        'picture_xl': _image('artist', item.get('ART_PICTURE'), 1000),
    }


def _playlist(item):
    return {
        'id': item.get('PLAYLIST_ID'),
        'title': item.get('TITLE'),
        'picture_small': _image('playlist', item.get('PLAYLIST_PICTURE'), 56),
        'picture_big': _image('playlist', item.get('PLAYLIST_PICTURE'), 500),
        'picture_xl': _image('playlist', item.get('PLAYLIST_PICTURE'), 1000),
    }


# Home sections as returned by deezer.pageProfile (tab=home), in display
# order: (key, label, view, adapter)
_HOME_SECTIONS = [
    ('top_track', 'Top tracks', TrackView, _track),
    ('top_album', 'Top albums', AlbumView, _album),
    ('top_artist', 'Top artists', ArtistView, _artist),
    ('playlists', 'Playlists', PlaylistView, _playlist),
    ('albums', 'Albums', AlbumView, _album),
    ('artists', 'Artists', ArtistView, _artist),
]


class PersonalActions(BaseActions):
    """Holds actions for a personal account"""

    @classmethod
    def index(cls):
        """Personal home: home sections plus Flow, without duplicates.

        Playlists/Albums/Artists come from the home sections themselves,
        so they are not listed twice; Flow is the only extra list.
        """
        icons = cls.app.args().get('path') + '/resources/icons'
        items = cls.home()
        if not items:
            # Home data unavailable: fall back to the plain lists.
            items = [
                BaseView({'path': '/personal/playlists'}, 'Playlists', True)
                .set_icon(icons + '/playlists.png'),
                BaseView({'path': '/personal/albums'}, 'Albums', True)
                .set_icon(icons + '/albums.png'),
                BaseView({'path': '/personal/artists'}, 'Artists', True)
                .set_icon(icons + '/artists.png'),
            ]
        items.append(
            BaseView({'path': '/personal/flow'}, 'Flow', True)
            .set_icon(icons + '/chart.png')
        )
        return items

    @classmethod
    def _home_data(cls):
        """Fetch the profile home tab (deezer.pageProfile, tab=home)."""
        api = Api.instance()
        if not getattr(api, 'user_id', None):
            api.call_gw_api('deezer.getUserData')
        if not getattr(api, 'user_id', None):
            # Fall back to the public API, which Personal already uses.
            try:
                api.user_id = api.request('user', 'me').get('id')
            except Exception as exc:  # pylint: disable=broad-except
                Logger.warn('Home: could not get user id: {}', exc)
        if not getattr(api, 'user_id', None):
            Logger.warn('Home: no user id available')
            return {}
        results = api.call_gw_api('deezer.pageProfile', {
            'user_id': int(api.user_id),
            'tab': 'home',
            'nb': 10000,
        })
        home = ((results.get('TAB') or {}).get('home')) or {}
        Logger.info('Home: pageProfile results keys {}', sorted(results.keys()))
        Logger.info(
            'Home: pageProfile sections {}',
            {key: len((value or {}).get('data') or [])
             for key, value in home.items() if isinstance(value, dict)},
        )
        return home

    @classmethod
    def _charts_data(cls):
        """Fallback: public API charts (already in public-API item format).

        The gw-light session inside Kodi may be anonymous, in which case
        deezer.pageProfile returns no sections. user/me/charts works with
        the same access token Personal already uses.
        """
        # There is no combined user/me/charts endpoint: personal charts
        # live under charts/tracks, charts/albums and charts/artists.
        # Playlists/albums/artists reuse the user/me/* lists Personal
        # already loads. Each section fails independently.
        endpoints = {
            'top_track': 'charts/tracks',
            'top_album': 'charts/albums',
            'top_artist': 'charts/artists',
            'playlists': 'playlists',
            'albums': 'albums',
            'artists': 'artists',
        }
        home = {}
        for key, method in endpoints.items():
            try:
                response = Api.instance().request('user', 'me', method)
            except Exception as exc:  # pylint: disable=broad-except
                Logger.warn('Home: fallback {} failed: {}: {}', method, type(exc).__name__, exc)
                continue
            data = (response or {}).get('data') or []
            Logger.info(
                'Home: fallback {} -> keys {} data {}',
                method,
                sorted(response.keys()) if isinstance(response, dict) else type(response).__name__,
                len(data),
            )
            if data:
                home[key] = {'data': data, '_public': True}
        Logger.info(
            'Home: charts fallback sections {}',
            {key: len(value['data']) for key, value in home.items()},
        )
        return home

    @classmethod
    def _sections(cls):
        home = cls._home_data()
        if not any((home.get(key) or {}).get('data')
                   for key, _label, _view, _adapter in _HOME_SECTIONS):
            home = cls._charts_data()
        return home

    @classmethod
    def home(cls):
        """Displays the home sections (top tracks/albums/artists, ...)."""
        home = cls._sections()
        items = []
        for key, label, _view, _adapter in _HOME_SECTIONS:
            section = home.get(key) or {}
            if section.get('data'):
                items.append(BaseView(
                    {'path': '/personal/home/{}'.format(key)}, label, True))
        return items

    @classmethod
    def home_section(cls, section):
        """Displays one home section."""
        home = cls._sections()
        for key, _label, view, adapter in _HOME_SECTIONS:
            if key == section:
                section_data = home.get(key) or {}
                data = section_data.get('data') or []
                if section_data.get('_public'):
                    return ListView(view, data)
                return ListView(view, [adapter(item) for item in data])
        return []

    @classmethod
    def playlists(cls):
        """Get the playlists of this user"""
        response = Api.instance().request('user', 'me', 'playlists')
        return ListView(PlaylistView, response)

    @classmethod
    def albums(cls):
        """Get the albums of this user"""
        response = Api.instance().request('user', 'me', 'albums')
        return ListView(AlbumView, response)

    @classmethod
    def artists(cls):
        """Get the artists of this user"""
        response = Api.instance().request('user', 'me', 'artists')
        return ListView(ArtistView, response)

    @classmethod
    def flow(cls):
        """Get the flow tracks of this user"""
        response = Api.instance().request('user', 'me', 'flow')
        return ListView(TrackView, response)
