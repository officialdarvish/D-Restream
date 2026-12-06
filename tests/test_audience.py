import unittest
from unittest.mock import patch
from audience import parse_channel,public_links,measure
class AudienceTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(parse_channel("https://youtu.be/abcdefghijk"),("youtube","abcdefghijk"))
        self.assertEqual(parse_channel("https://www.twitch.tv/SomeUser"),("twitch","someuser"))
        self.assertEqual(parse_channel("https://kick.com/test-user"),("kick","test-user"))
        for raw in ("https://kick.com/popout/darviishh/chat","https://www.kick.com/popout/Darviishh/chat/"):
            self.assertEqual(parse_channel(raw),("kick","darviishh"))
        for raw in ("https://kick.com/popout/darviishh/chat/extra","https://kick.com/popout/darviishh/chat?redirect=x","https://kick.com.evil.example/popout/darviishh/chat","https://kick.com/popout/directory/chat"):
            with self.assertRaises(ValueError):parse_channel(raw)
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


    def test_signed_kick_webhook(self):
        import time,base64
        from datetime import datetime,timezone
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import rsa,padding
        from audience import verify_kick_event
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        now=int(time.time())
        stamp=datetime.fromtimestamp(now,timezone.utc).isoformat()
        body=b'{"content":"message"}'
        signature=key.sign(("event-id."+stamp+".").encode()+body,padding.PKCS1v15(),hashes.SHA256())
        headers={"Kick-Event-Message-Id":"event-id","Kick-Event-Message-Timestamp":stamp,"Kick-Event-Signature":base64.b64encode(signature).decode()}
        with patch("audience.kick_public_key",return_value=key.public_key()):
            self.assertTrue(verify_kick_event(headers,body,now))
            self.assertFalse(verify_kick_event(headers,body+b"!",now))
            self.assertFalse(verify_kick_event(headers,body,now+601))
            self.assertFalse(verify_kick_event({**headers,"Kick-Event-Message-Id":"different"},body,now))

    @patch("audience.app_token",return_value="fake-token")
    @patch("audience.oauth_read")
    def test_verify_kick_reuses_registered_subscription(self,read,token):
        from audience import verify_dock_channel
        read.side_effect=[
            {"data":[{"slug":"demo","broadcaster_user_id":123}]},
            {"data":[{"event":"chat.message.sent","method":"webhook","version":1,"id":"sub-test","broadcaster_user_id":123}]}
        ]
        self.assertEqual(verify_dock_channel("kick","demo",{"kick_client":"client","kick_secret":"secret"}),(123,"sub-test"))
        with self.assertRaises(ValueError):verify_dock_channel("kick","demo",{})

    def test_kick_verification_distinguishes_stages_and_sanitizes_errors(self):
        import urllib.error
        from audience import verify_dock_channel,DockVerificationError
        creds={"kick_client":"client","kick_secret":"secret"}
        for step,code,notice in (("token",401,"dock_token"),("channel",403,"dock_blocked"),("subscription_list",429,"dock_rate_limit"),("subscription_create",400,"dock_subscription_create")):
            error=urllib.error.HTTPError("https://example.com/secret",code,"SECRET BODY",{},None)
            channel={"data":[{"slug":"demo","broadcaster_user_id":123}]}
            with patch("audience.app_token",side_effect=error if step=="token" else None,return_value="fake-token"),patch("audience.oauth_read",side_effect=[error] if step=="channel" else [channel,error] if step=="subscription_list" else [channel,{"data":[]}]),patch("audience.OPENER.open",side_effect=error):
                with self.assertRaises(DockVerificationError) as caught:verify_dock_channel("kick","demo",creds)
            self.assertEqual((caught.exception.stage,caught.exception.status,caught.exception.notice),(step,code,notice))
            self.assertNotIn("SECRET",str(caught.exception))
        with patch("audience.app_token",return_value="fake-token"),patch("audience.oauth_read",return_value={"data":[]}):
            with self.assertRaises(DockVerificationError) as caught:verify_dock_channel("kick","demo",creds)
        self.assertEqual(caught.exception.notice,"dock_channel")

    @patch("audience.app_token",return_value="fake-token")
    @patch("audience.oauth_read")
    @patch("audience.OPENER.open")
    def test_kick_subscription_create_official_schema(self,op,read,token):
        import json
        from audience import verify_dock_channel
        read.side_effect=[{"data":[{"slug":"demo","broadcaster_user_id":123}]},{"data":[]}]
        op.return_value.__enter__.return_value.read.return_value=b'{"data":[{"name":"chat.message.sent","version":1,"subscription_id":"sub-new","error":""}]}'
        self.assertEqual(verify_dock_channel("kick","demo",{"kick_client":"client","kick_secret":"secret"}),(123,"sub-new"))
        self.assertEqual(json.loads(op.call_args.args[0].data),{"broadcaster_user_id":123,"events":[{"name":"chat.message.sent","version":1}],"method":"webhook"})
