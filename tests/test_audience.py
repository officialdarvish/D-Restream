import unittest
from unittest.mock import patch
from audience import parse_channel,public_links,measure
class AudienceTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(parse_channel("https://youtu.be/abcdefghijk"),("youtube","abcdefghijk"))
        self.assertEqual(parse_channel("https://www.twitch.tv/SomeUser"),("twitch","someuser"))
        self.assertEqual(parse_channel("https://kick.com/test-user"),("kick","test-user"))
        for raw in ("http://localhost/abc","https://www.youtube.com.evil.example/watch?v=abcdefghijk","https://user@twitch.tv/test","https://twitch.tv:443/test","https://www.youtube.com/@channel"):
            with self.assertRaises(ValueError):parse_channel(raw)
        self.assertIn("parent=example.com",public_links("twitch","someuser","example.com")[1])
    @patch("audience.read_api")
    def test_counts(self,mock):
        mock.return_value={"items":[{"liveStreamingDetails":{"actualStartTime":"time","concurrentViewers":"123"}}]}
        self.assertEqual(measure("youtube","abcdefghijk",{"youtube_key":"test"})["viewers"],123)
        mock.return_value={"data":[]}
        self.assertEqual(measure("twitch","someuser",{"twitch_client":"id","twitch_token":"token"})["state"],"offline")
        mock.return_value={"data":[{"stream":{"is_live":True,"viewer_count":0}}]}
        self.assertIsNone(measure("kick","someuser",{"kick_token":"token"})["viewers"])
        self.assertEqual(measure("youtube","abcdefghijk",{})["state"],"unconfigured")

    def test_aparat_and_kick_docks(self):
        from audience import dock_link
        self.assertEqual(parse_channel("https://www.aparat.com/streamer/live"),("aparat","streamer"))
        self.assertEqual(dock_link("kick","streamer","example.com"),"https://kick.com/popout/streamer/chat")
        self.assertEqual(dock_link("aparat","streamer","example.com"),"https://www.aparat.com/streamer/live/cockpit")
        self.assertIsNone(measure("aparat","streamer",{})["viewers"])
    @patch("audience.OPENER.open")
    def test_app_token_cache(self,op):
        from audience import app_token,TOKENS
        import json
        TOKENS.clear()
        op.return_value.__enter__.return_value.read.return_value=json.dumps({"access_token":"fake-token","expires_in":3600}).encode()
        creds={"kick_client":"test-client","kick_secret":"test-secret"}
        self.assertEqual(app_token("kick",creds),"fake-token")
        self.assertEqual(app_token("kick",creds),"fake-token")
        self.assertEqual(op.call_count,1)
        self.assertEqual(op.call_args.args[0].full_url,"https://id.kick.com/oauth/token")
        TOKENS.clear()

    @patch("audience.read_api")
    @patch("audience.app_token",side_effect=["expired","renewed"])
    @patch("audience.forget_token")
    def test_oauth_renews_on_401(self,forget,token,read):
        import urllib.error
        from audience import oauth_read
        read.side_effect=[urllib.error.HTTPError("https://api.kick.com",401,"Unauthorized",{},None),{"data":[]}]
        creds={"kick_client":"client","kick_secret":"secret"}
        self.assertEqual(oauth_read("kick",creds,"https://api.kick.com/public/v1/channels",{"slug":"demo"}),{"data":[]})
        self.assertEqual(token.call_count,2)
        forget.assert_called_once_with("kick",creds)
        self.assertEqual(read.call_args.args[2]["Authorization"],"Bearer renewed")
