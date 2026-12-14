# -*- coding: utf-8 -*-
"""
Provide a simple wrapper around Deezer API (with streaming).
"""

import hashlib
from math import ceil
import os
import pickle
from random import randint
from time import time
from Cryptodome.Hash import MD5
from Cryptodome.Cipher import Blowfish, AES
import requests
import xbmcvfs

from lib import Settings
from lib.exceptions import ApiException, ApiExceptionFinder, LoadedCredentialsException, EmptyCredentialsException
from lib.helpers.logger import Logger


class Api(object):
    """
    Api class holds user login and password.
    It is responsible for obtaining access_token automatically when a request is made
    """

    _API_BASE_URL = "http://api.deezer.com/2.0/{service}/{id}/{method}"
    _API_BASE_STREAMING_URL = "https://media.deezer.com/v1/get_url"
    _API_AUTH_URL = "https://connect.deezer.com/oauth/user_auth.php"
    _API_SID_URL = "https://connect.deezer.com/oauth/auth.php"
    _API_BASE_GW_URL = 'https://www.deezer.com/ajax/gw-light.php'
    _CLIENT_ID = "447462"
    _CLIENT_SECRET = "a83bf7f38ad2f137e444727cfc3775cf"
    __CACHE_FILE = xbmcvfs.translatePath('special://profile/addon_data/plugin.audio.deezer/deezer-api.pickle')

    __INSTANCE = None

    @classmethod
    def instance(cls):
        """
        Gets the running instance of the API.
        If no instance is running, tries to get it from file.
        Else creates a new instance and tries to get a token from Deezer API.

        :return:
        """
        Logger.debug("Getting Api instance ...")

        if cls.__INSTANCE is None:
            try:
                Logger.debug("Trying to get Api instance from file ...")
                cls.__INSTANCE = cls.load()
            except IOError:
                Logger.debug("Api instance not saved, trying to get token ...")

                cls.__INSTANCE = cls(
                    Settings.get('email'),
                    Settings.get('password')
                )
            except LoadedCredentialsException:
                Logger.warn("Loaded bad API credentials, trying from settings values ...")
                cls.clean_cache()

                cls.__INSTANCE = cls(
                    Settings.get('email'),
                    Settings.get('password')
                )

        return cls.__INSTANCE

    @classmethod
    def clean_cache(cls) -> None:
        """Cleans the API cache"""
        Logger.debug("Cleaning API cache ...")
        xbmcvfs.delete(Api.__CACHE_FILE)
        cls.__INSTANCE = None

    def __init__(self, email: str, password: str):
        """
        Instantiate a Connection object from email and password.

        :param str email: The user's email
        :param str password: The user's password
        :raise EmptyCredentialsException: If the credentials are empty
        """
        Logger.debug("Creating new API connection ...")
        self._email = email
        self._password = ""
        self.set_password(password)
        self._access_token = None

        if self.empty_credentials():
            raise EmptyCredentialsException("email and password are required!")

        self.s = requests.Session()
        self.s.headers.update({
            'accept': '*/*',
            'user-agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/96.0.4664.110 Safari/537.36',
            'content-type': 'text/plain;charset=UTF-8',
            'origin': 'https://www.deezer.com',
            'sec-fetch-site': 'same-origin',
            'sec-fetch-mode': 'same-origin',
            'sec-fetch-dest': 'empty',
            'referer': 'https://www.deezer.com/',
            'accept-language': 'en-US,en;q=0.9',
        })
        self.s.get('https://www.deezer.com')

        self._obtain_access_token()

        self._obtain_api_token()

    def set_password(self, password: str) -> None:
        """
        Save md5 of user password.

        :param str password: The user's password to save
        """
        md5 = hashlib.md5()
        md5.update(password.encode("utf-8"))
        self._password = md5.hexdigest()

    def save(self) -> None:
        """
        Save the connection to a file in kodi special temp folder.
        """
        Logger.debug("Saving Api in '{}'".format(Api.__CACHE_FILE))

        with open(Api.__CACHE_FILE, 'wb') as file:
            pickle.dump(self, file, pickle.HIGHEST_PROTOCOL)

    @classmethod
    def save_instance(cls) -> None:
        """Save the current instance, if one was actually created."""
        if cls.__INSTANCE is not None:
            cls.__INSTANCE.save()

    @staticmethod
    def load(cache_file: str = __CACHE_FILE):
        """
        Loads a connection from a file.

        :return: an Api object
        """
        Logger.debug("Getting Api from file {}".format(cache_file))

        with open(cache_file, 'rb') as file:
            cls = pickle.load(file)

        if cls.empty_credentials(check_token=True):
            raise LoadedCredentialsException("Loaded empty email or password")

        # Self-heal caches saved by older versions after a gateway error
        # cleared every session cookie. Such a pickle looks valid (email,
        # password hash and access token are present) but every gw-light
        # call then fails, which made all following tracks unplayable.
        session = getattr(cls, 's', None)
        cookies = getattr(session, 'cookies', None)
        cookie_names = Api._cookie_names(cookies)
        Logger.debug("Loaded session cookies: {}", cookie_names)
        # A cleared session does not stay empty: later anonymous calls set
        # incidental cookies (e.g. dzr_uniq_id), so checking only
        # len(cookies) let the poisoned cache from v3.0.4 survive into
        # v3.0.5. Require an actual auth cookie (sid/arl).
        if (
            not cookie_names.intersection({'sid', 'arl'})
            or not getattr(cls, 'api_token', None)
            or not getattr(cls, 'license_token', None)
        ):
            raise LoadedCredentialsException(
                "Loaded session without auth cookies/tokens: {}".format(sorted(cookie_names))
            )

        return cls

    @staticmethod
    def _cookie_names(cookies):
        if cookies is None:
            return set()
        try:
            return set(cookies.get_dict().keys())
        except Exception:
            pass
        names = set()
        try:
            for cookie in cookies:
                names.add(getattr(cookie, 'name', str(cookie)))
        except TypeError:
            pass
        return names

    def empty_credentials(self, check_token: bool = False) -> bool:
        """
        Checks if credentials are empty.

        :param check_token: Tells wether or not to check the access token
        :return: True if any credential is empty, False if there are all filled
        """
        empty_creds = self._email == "" or self._password == ""
        empty_tok = False

        if check_token:
            empty_tok = self._access_token is None

        return empty_creds or empty_tok

    def _obtain_access_token(self) -> None:
        """
        Obtain access token by pretending to be a smart tv.
        """
        Logger.debug("Connection: Getting access token from API ...")
        hashed_params = hashlib.md5(f'{self._CLIENT_ID}{self._email}{self._password}{self._CLIENT_SECRET}'.encode('utf-8')).hexdigest()
        # Deezer now expects a session id (cookie) before the login call.
        self.s.get(self._API_SID_URL)
        resp = self.s.get(self._API_AUTH_URL, params={
            'app_id': self._CLIENT_ID,
            'login': self._email,
            'password': self._password,
            'hash': hashed_params,
        })
        Logger.debug("Auth response: HTTP {} {}", resp.status_code, resp.text[:300])
        try:
            response = resp.json()
        except ValueError:
            raise ApiException('Login failed', 'HTTP {}: {}'.format(resp.status_code, resp.text[:200]))
        if 'access_token' not in response and 'error' not in response:
            raise ApiException('Login failed', 'Unexpected response: {}'.format(str(response)[:200]))
        Api.check_error(response)
        self._access_token = response['access_token']


    def _obtain_api_token(self) -> None:
        """
        Obtain api token from gw_api.
        """
        Logger.debug("Connection: Getting api token ...")
        self.call_gw_api('deezer.getUserData')
        # TODO : allow login with ARL
        #arl = self.call_gw_api('user.getArl')
        #self.s.cookies.set('arl', self._arl, domain='.deezer.com')


    def call_gw_api(self, method, payload=None):
        api_token = '' if method in ('deezer.getUserData', 'user.getArl') else getattr(self, 'api_token', '')
        params = {
            'method': method,
            'input': 3,
            'api_version': 1.0,
            'api_token': api_token or '',
            'cid': randint(0, 1_000_000_000),
        }
        try:
            resp = self.s.post(
                self._API_BASE_GW_URL, params=params, json=payload or {}, timeout=15
            ).json()
        except (ValueError, requests.RequestException) as exc:
            Logger.warn("gw-light {} failed: {}", method, exc)
            if method == 'deezer.getUserData':
                self.renew_timestamp = 0
            return {}

        if not isinstance(resp, dict):
            Logger.warn("gw-light {} returned unexpected response", method)
            return {}

        error = resp.get('error')
        if error:
            # Never clear the session cookies here. One unavailable track
            # (for example a user-uploaded track with a negative ID, for
            # which deezer.pageTrack returns an error) used to destroy the
            # whole session; the cleared session was then pickled, so every
            # following track failed with "Unable to get url" as well.
            Logger.warn("gw-light {} error: {}", method, error)
            if method == 'deezer.getUserData':
                # Force a retry on the next request instead of trusting a
                # stale license/api token for another hour.
                self.renew_timestamp = 0
            return {}

        results = resp.get('results')
        if not isinstance(results, dict):
            return {}

        if method == 'deezer.getUserData':
            user = results.get('USER') or {}
            options = user.get('OPTIONS') or {}
            if user.get('USER_ID'):
                self.user_id = user.get('USER_ID')
            if not results.get('checkForm') or not options.get('license_token'):
                Logger.warn("deezer.getUserData returned no api/license token")
                self.renew_timestamp = 0
                return {}
            self.api_token = results['checkForm']
            self.country = results.get('COUNTRY')
            self.user_id = user.get('USER_ID')
            self.license_token = options['license_token']
            self.license_expiration = self._normalize_expiry(
                options.get('expiration_timestamp')
            )
            self.renew_timestamp = ceil(time())
            self.language = (
                ((user.get('SETTING') or {}).get('global') or {}).get('language')
            )
            self.available_formats = ['MP3_128']
            format_dict = {'web_hq': 'MP3_320', 'web_lossless': 'FLAC'}
            for k, v in format_dict.items():
                if options.get(k):
                    self.available_formats.append(v)
            # Newer accounts report rights via web_sound_quality instead.
            sound_quality = options.get('web_sound_quality') or {}
            if isinstance(sound_quality, dict):
                if sound_quality.get('high') and 'MP3_320' not in self.available_formats:
                    self.available_formats.append('MP3_320')
                if sound_quality.get('lossless') and 'FLAC' not in self.available_formats:
                    self.available_formats.append('FLAC')
            Logger.info(
                "Session renewed: formats={} license_expires_in={}s cookies={}",
                self.available_formats,
                int(self.license_expiration - time()) if self.license_expiration else None,
                sorted(self._cookie_names(getattr(self.s, 'cookies', None))),
            )
        return results

    @staticmethod
    def _normalize_expiry(value):
        try:
            value = float(value or 0)
        except (TypeError, ValueError):
            return 0
        if value > 1e12:  # milliseconds
            value /= 1000.0
        if 0 < value < 86400:  # a duration, not a timestamp
            value = time() + value
        return value

    def _needs_renew(self):
        if time() - getattr(self, 'renew_timestamp', 0) >= 3600:
            return True
        expiry = getattr(self, 'license_expiration', 0) or 0
        return bool(expiry) and expiry - time() < 60

    def _relogin(self):
        """Full fresh login from settings, replacing the whole session."""
        email = Settings.get('email')
        password = Settings.get('password')
        if not email or not password:
            Logger.warn("Cannot re-login: empty credentials in settings")
            return False
        Logger.warn("Re-logging in with a fresh session ...")
        try:
            self.__init__(email, password)
        except Exception as exc:  # ApiException, requests errors, ...
            Logger.warn("Re-login failed: {}", exc)
            self.renew_timestamp = 0
            return False
        return bool(getattr(self, 'license_token', None))

    def request(
            self,
            service: str,
            identifiant: str = '',
            method: str = '',
            parameters: str = None
    ):
        """
        Make request to the API and return response as a dict.\n
        Parameters names are the same as described in
        the Deezer API documentation (https://developers.deezer.com/api).

        :param str service:     The service to request
        :param str identifiant: Item's ID in the service
        :param str method:      Service method
        :param dict parameters: Additional parameters at the end
        :return:                JSON response as dict
        """
        Logger.debug(
            "Requesting {} ...".format('/'.join([str(service), str(identifiant), str(method)]))
        )

        if parameters is None:
            parameters = {}

        url = self._API_BASE_URL.format(service=service, id=identifiant, method=method)
        response = self.s.get(url, params=_merge_two_dicts(
            {'output': 'json', 'access_token': self._access_token},
            parameters
        )).json()

        # if there is a next url, call it
        if 'next' in response:
            response['data'] += Api.request_url(response['next'])['data']

        Api.check_error(response)

        return response

    @staticmethod
    def request_url(url: str):
        """
        Send a GET request to `url`.

        :param str url: Url to query
        :return: JSON response as dict
        """
        Logger.debug("Making custom request ...")

        response = requests.get(url).json()

        # if there is a next url, call it and append data
        if 'next' in response:
            response['data'] += Api.request_url(response['next'])['data']

        Api.check_error(response)

        return response


    def get_track_url(self, id, track_token, track_token_expiry, format):
        # renews license token
        if self._needs_renew():
            self.call_gw_api('deezer.getUserData')
        # renews track token (expiry may arrive as a string)
        try:
            expiry = float(track_token_expiry or 0)
        except (TypeError, ValueError):
            expiry = 0
        if not track_token or time() >= expiry:
            song_data = self.call_gw_api('song.getData', {'sng_id': id, 'array_default': ['TRACK_TOKEN']})
            if isinstance(song_data, dict) and song_data.get('TRACK_TOKEN'):
                track_token = song_data['TRACK_TOKEN']
        if not track_token or not getattr(self, 'license_token', None):
            Logger.warn(
                "No track/license token for track {} (track_token={}, license_token={})",
                id, bool(track_token), bool(getattr(self, 'license_token', None))
            )
            return '', ''

        formats = format if isinstance(format, (list, tuple)) else [format]
        payload = {
            'license_token': self.license_token,
            'media': [
                {
                    'type': 'FULL',
                    'formats': [{'cipher': 'BF_CBC_STRIPE', 'format': fmt} for fmt in formats]
                }
            ],
            'track_tokens': [track_token]
        }
        self._last_get_url_status = None
        self._last_get_url_errors = []
        try:
            response = self.s.post(self._API_BASE_STREAMING_URL, json=payload, timeout=15)
            self._last_get_url_status = getattr(response, 'status_code', None)
            resp = response.json()
        except (ValueError, requests.RequestException) as exc:
            Logger.warn(
                "get_url failed for track {} formats={} http={}: {}",
                id, formats, self._last_get_url_status, exc
            )
            return '', ''
        data_list = (resp.get('data') or []) if isinstance(resp, dict) else []
        if data_list and isinstance(data_list[0], dict):
            media_list = data_list[0].get('media') or []
            for media in media_list:
                sources = media.get('sources') or []
                if sources and sources[0].get('url'):
                    return sources[0]['url'], media.get('format') or formats[0]
            self._last_get_url_errors = data_list[0].get('errors') or []
        elif isinstance(resp, dict) and resp.get('errors'):
            self._last_get_url_errors = resp['errors']
        elif isinstance(resp, dict) and resp.get('error'):
            self._last_get_url_errors = [resp['error']]
        # Always log a sanitized summary on failure (never tokens/URLs).
        # v3.0.5 stayed silent when get_url returned no data/errors at all,
        # which hid whether this was HTTP 403, an empty body, etc.
        error_codes = {
            e.get('code') for e in self._last_get_url_errors if isinstance(e, dict)
        }
        log = Logger.info if error_codes and error_codes <= {2002} else Logger.warn
        log(
            "get_url no media for track {} formats={} http={} keys={} data_len={} errors={}",
            id, formats, self._last_get_url_status,
            sorted(resp.keys()) if isinstance(resp, dict) else type(resp).__name__,
            len(data_list), self._last_get_url_errors,
        )
        return '', ''
    

    def get_legacy_track_url(self, md5_origin, format, id, media_version):
        format_num = {
            'MP3_MISC': '0',
            'MP3_128': '1',
            'MP4_RA1': '13',
            'MP4_RA2': '14',
            'MP4_RA3': '15',
            'MHM1_RA1': '16',
            'MHM1_RA2': '17',
            'MHM1_RA3': '18'
        }[format]
        # mashing a bunch of metadata and hashing it with MD5
        info = b"\xa4".join([i.encode() for i in [
            md5_origin, format_num, str(id), str(media_version)
        ]])
        hash = MD5.new(info).hexdigest()
        # hash + metadata
        hash_metadata = hash.encode() + b"\xa4" + info + b"\xa4"
        # padding
        while len(hash_metadata) % 16 > 0:
            hash_metadata += b"\0"
        # AES encryption
        track_url_key = "jo6aey6haid2Teih" 
        legacy_url_cipher = AES.new(track_url_key.encode('ascii'), AES.MODE_ECB)
        result = legacy_url_cipher.encrypt(hash_metadata).hex()
        # getting url
        return f"https://cdns-proxy-{md5_origin[0]}.dzcdn.net/mobile/1/{result}"
    

    def dl_track(self, id, url, path):
        md5_id = MD5.new(str(id).encode()).hexdigest().encode('ascii')
        bf_secret = "g4el58wc0zvf9na1".encode('ascii')
        bf_key = bytes([md5_id[i] ^ md5_id[i + 16] ^ bf_secret[i] for i in range(16)])
        req = requests.get(url, stream=True, timeout=30)
        req.raise_for_status()
        part_path = path + '.part'
        buf = b""
        chunk_index = 0
        try:
            with open(part_path, "wb") as file:
                for raw in req.iter_content(8192):
                    if not raw:
                        continue
                    buf += raw
                    while len(buf) >= 2048:
                        block = buf[:2048]
                        buf = buf[2048:]
                        # every 3rd chunk is encrypted
                        if chunk_index % 3 == 0:
                            # yes, the cipher has to be reset on every chunk.
                            cipher = Blowfish.new(bf_key, Blowfish.MODE_CBC, b"\x00\x01\x02\x03\x04\x05\x06\x07")
                            block = cipher.decrypt(block)
                        file.write(block)
                        chunk_index += 1
                if buf:
                    file.write(buf)
            os.replace(part_path, path)
        except Exception:
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            raise

    def _track_data(self, identifiant):
        """Return track data from deezer.pageTrack, else song.getData.

        pageTrack has no DATA for some tracks (notably user-uploaded tracks
        with negative IDs). song.getData returns the track dict directly
        and may still carry a TRACK_TOKEN / FALLBACK for them.
        """
        if not str(identifiant).startswith('-'):
            page_resp = self.call_gw_api('deezer.pageTrack', {'sng_id': identifiant})
            t_data = page_resp.get('DATA') if isinstance(page_resp, dict) else None
            if isinstance(t_data, dict) and t_data:
                return t_data
        song_data = self.call_gw_api('song.getData', {'sng_id': identifiant})
        if isinstance(song_data, dict) and song_data:
            inner = song_data.get('DATA')
            if isinstance(inner, dict) and inner:
                return inner
            if song_data.get('SNG_ID') or song_data.get('TRACK_TOKEN'):
                return song_data
        return None

    def _resolve_once(self, identifiant):
        """One resolution pass. Sets _last_failure_kind on failure."""
        self._last_failure_kind = None
        if self._needs_renew():
            self.call_gw_api('deezer.getUserData')

        t_data = self._track_data(identifiant)
        if t_data is None:
            self.call_gw_api('deezer.getUserData')
            t_data = self._track_data(identifiant)
        if t_data is None:
            self._last_failure_kind = 'no_data'
            Logger.warn(
                "No DATA returned for track {} (unavailable or user-uploaded track)",
                identifiant
            )
            return '', 'MP3_128', identifiant

        available = getattr(self, 'available_formats', ['MP3_128']) or ['MP3_128']
        preferred_formats = list(reversed(available))
        for fallback_fmt in ('MP3_128', 'MP3_64', 'MP3_MISC'):
            if fallback_fmt not in preferred_formats:
                preferred_formats.append(fallback_fmt)

        candidates = []
        seen_ids = set()
        track = t_data
        while isinstance(track, dict) and track:
            track_id = str(track.get('SNG_ID') or identifiant)
            if track_id not in seen_ids:
                seen_ids.add(track_id)
                candidates.append(track)
            track = track.get('FALLBACK')

        for track in candidates:
            track_id = str(track.get('SNG_ID') or identifiant)
            track_token = track.get('TRACK_TOKEN')
            track_token_expiry = track.get('TRACK_TOKEN_EXPIRE') or 0
            try:
                expiry_in = int(float(track_token_expiry) - time())
            except (TypeError, ValueError):
                expiry_in = None
            Logger.debug(
                "Candidate {} token={} token_expires_in={}s size320={} size128={} "
                "size={} media_version={} rights={}",
                track_id, bool(track_token), expiry_in,
                track.get('FILESIZE_MP3_320'), track.get('FILESIZE_MP3_128'),
                track.get('FILESIZE'), track.get('MEDIA_VERSION'),
                str(track.get('RIGHTS'))[:200],
            )

            if track.get('RIGHTS') == {} and len(candidates) > 1:
                Logger.info(
                    "Candidate {} has no stream rights; trying FALLBACK", track_id
                )
                self._last_failure_kind = 'rights'
                continue
            url, actual_fmt = self.get_track_url(
                track_id, track_token, track_token_expiry, preferred_formats
            )
            if url:
                return url, actual_fmt, track_id
            if getattr(self, '_last_get_url_status', None) in (401, 403):
                self._last_failure_kind = 'auth'
                break
            error_codes = {
                e.get('code') for e in getattr(self, '_last_get_url_errors', [])
                if isinstance(e, dict)
            }
            if error_codes and error_codes <= {2002}:
                # Rights/geo refusal for this candidate: other formats with
                # the same token will not help, try the FALLBACK candidate.
                self._last_failure_kind = 'rights'
                continue
            if track_id.startswith('-') and getattr(self, '_last_get_url_status', None) not in (401, 403):
                # User-uploaded track with no media in any format
                # (MP3_MISC included): genuinely unavailable. Retrying
                # per-format / renewing / re-logging in only added ~4s
                # of delay per uploaded track in the playlist.
                self._last_failure_kind = 'unavailable'
                continue
            for fmt in preferred_formats:
                url, actual_fmt = self.get_track_url(
                    track_id, track_token, track_token_expiry, fmt
                )
                if url:
                    return url, actual_fmt, track_id
                if getattr(self, '_last_get_url_status', None) in (401, 403):
                    self._last_failure_kind = 'auth'
                    break
            if self._last_failure_kind == 'auth':
                break

        if self._last_failure_kind is None:
            # Silent/empty get_url response for a catalog track: stale
            # license or session mismatch is the likely cause.
            self._last_failure_kind = (
                'rights' if getattr(self, '_last_get_url_errors', []) else 'auth'
            )
        Logger.warn(
            "No playable media for track {} (candidates={} kind={} http={})",
            identifiant, sorted(seen_ids), self._last_failure_kind,
            getattr(self, '_last_get_url_status', None),
        )
        return '', 'MP3_128', identifiant

    def resolve_streaming(self, identifiant: str = '', st_type: str = 'track'):
        """
        Resolve streaming URL, actual audio format, and effective track ID.
        Tries the highest available account quality first with fallback down
        to MP3_128, supports FALLBACK entries, and self-heals a stale
        session: renew license once, then full re-login once, when get_url
        fails in an auth-like way (401/403 or a silent empty response).
        Rights refusals (code 2002) and missing DATA do not trigger a
        re-login, so an unavailable playlist does not login per track.
        """
        identifiant = str(identifiant)
        Logger.info(
            "Connection: Requesting streaming for {} with id {} ...".format(st_type, identifiant)
        )
        result = self._resolve_once(identifiant)
        if result[0] or self._last_failure_kind != 'auth':
            return result

        Logger.warn("Auth-like get_url failure; renewing session and retrying ...")
        self.call_gw_api('deezer.getUserData')
        result = self._resolve_once(identifiant)
        if result[0] or self._last_failure_kind != 'auth':
            return result

        if self._relogin():
            result = self._resolve_once(identifiant)
        return result

    def request_streaming(self, identifiant: str = '', st_type: str = 'track'):
        """
        Make a request to get the streaming url of `type` with `id`.

        :param str identifiant: ID of the requested item
        :param str st_type: Type of the requested item
        :return: Stream URL string
        """
        url, _, _ = self.resolve_streaming(identifiant, st_type)
        return url


    @staticmethod
    def check_error(response):
        """
        Checks for errors in every response.
        If errors are found, throws the corresponding exception.

        :param response: The json response to check
        :return: The verified json response
        """
        if 'error' in response:
            ApiExceptionFinder.from_error(response['error'])

        return response


def _merge_two_dicts(lhs: dict, rhs: dict) -> dict:
    """
    Given two dicts, merge them into a new dict as a shallow copy.

    :param dict lhs: First dict
    :param dict rhs: Second dict
    :return: Merged dict
    """
    res = lhs.copy()
    res.update(rhs)
    return res
