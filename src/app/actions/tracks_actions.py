import glob
import os
from time import time

import xbmcgui
import xbmcplugin
import xbmcvfs
from app.actions.base_actions import BaseActions
from app.http import Api
from lib.helpers.logger import Logger


class TracksActions(BaseActions):
    """Holds tracks related actions"""

    @staticmethod
    def _cleanup_temp_tracks(temp_dir: str, max_age: float = 3600) -> None:
        """Remove decrypted temp tracks older than max_age seconds.

        Deleting every temp track on each play removed the previous
        track's file while Kodi still had it queued, producing
        "VideoPlayerCodec: Error opening file deezer-*.mp3" /
        "PAPlayer::QueueNextFileEx - Failed to create the decoder".
        """
        cutoff = time() - max_age
        for pattern in ('deezer-*.mp3', 'deezer-*.flac', 'deezer-*.part'):
            for old_file in glob.glob(os.path.join(temp_dir, pattern)):
                try:
                    if os.path.getmtime(old_file) < cutoff:
                        os.remove(old_file)
                except OSError:
                    pass

    @classmethod
    def play(cls, identifiant):
        """
        Get and return the streaming url of the track with the given ID.

        :param identifiant: ID of the track to stream
        :return: track's stream url
        """
        url, fmt, effective_id = Api.instance().resolve_streaming(identifiant)
        if url.startswith('http'):
            temp_dir = xbmcvfs.translatePath('special://temp/')
            cls._cleanup_temp_tracks(temp_dir)

            is_flac = fmt == 'FLAC'
            ext = 'flac' if is_flac else 'mp3'
            mime = 'audio/flac' if is_flac else 'audio/mpeg'
            filename = 'deezer-{}-{}.{}'.format(effective_id, int(time() * 1000), ext)
            path = os.path.join(temp_dir, filename)

            Logger.info("Playing track {} (effective={}) in format {} -> {}".format(identifiant, effective_id, fmt, path))
            Api.instance().dl_track(effective_id, url, path)

            item = xbmcgui.ListItem(path=path)
            item.setMimeType(mime)
            item.setContentLookup(False)
            xbmcplugin.setResolvedUrl(cls.app.args().addon_handle, True, listitem=item)
        else:
            Logger.warn("Unable to get url of track " + identifiant)
            xbmcgui.Dialog().notification(
                "Unplayable track",
                "Track " + identifiant + " cannot be played.",
                xbmcgui.NOTIFICATION_WARNING,
                sound=False
            )
            xbmcplugin.setResolvedUrl(cls.app.args().addon_handle, False, xbmcgui.ListItem())
        return None
