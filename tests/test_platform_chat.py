import json
import unittest
from unittest.mock import patch
from platform_chat import slug_from_url,decode_message,resolve_room,Room,room_snapshot,ROOMS,MAX_ROOMS,LOCK

class PlatformChatTest(unittest.TestCase):
    def test_strict_urls(self):
        self.assertEqual(slug_from_url("https://kick.com/popout/Darviishh/chat"),"darviishh")
        for raw in ("http://kick.com/popout/a/chat","https://kick.com.evil/popout/a/chat","https://kick.com@localhost/popout/a/chat","https://kick.com:443/popout/a/chat","https://kick.com/popout/a/chat?x=y","https://kick.com/popout/a/chat#x","https://kick.com/popout/a/../chat","https://kick.com/popout/%61/chat","https://kick.com/popout/settings/chat"):
            with self.assertRaises(ValueError):slug_from_url(raw)

    @patch("platform_chat.OPENER.open")
    def test_resolve_fixed_public_endpoint(self,op):
        op.return_value.__enter__.return_value.read.return_value=b'{"slug":"demo","chatroom":{"id":123}}'
        self.assertEqual(resolve_room("demo"),123)
        self.assertEqual(op.call_args.args[0].full_url,"https://kick.com/api/v2/channels/demo")
        op.return_value.__enter__.return_value.read.return_value=b'{"slug":"other","chatroom":{"id":123}}'
        with self.assertRaises(ValueError):resolve_room("demo")

    def test_messages_are_scoped_bounded_and_deduplicated(self):
        channel="chatrooms.123.v2"
        frame={"event":"App\\Events\\ChatMessageEvent","channel":channel,"data":json.dumps({"id":"one","sender":{"username":"viewer"},"content":"<script>safe</script>"})}
        msg=decode_message(frame,channel)
        self.assertEqual(msg["content"],"<script>safe</script>")
        self.assertIsNone(decode_message(frame,"chatrooms.456.v2"))
        self.assertIsNone(decode_message(dict(frame,event="other"),channel))
        room=Room("demo")
        room.add(msg);room.add(msg)
        self.assertEqual(len(room.messages),1)
        for i in range(150):room.add(dict(msg,id=str(i)))
        self.assertEqual(len(room.messages),100)
        self.assertEqual(room.sequence,151)

    @patch("platform_chat.threading.Thread")
    def test_shared_room_and_capacity(self,thread):
        try:
            a=room_snapshot("demo");b=room_snapshot("demo")
            self.assertEqual(a["version"],b["version"])
            thread.assert_called_once()
            for i in range(MAX_ROOMS-1):room_snapshot("room"+str(i))
            self.assertEqual(room_snapshot("overflow")["state"],"busy")
        finally:
            with LOCK:ROOMS.clear()

    def test_pusher_handshake_and_message_flow(self):
        from unittest.mock import Mock
        room=Room("demo")
        channel="chatrooms.123.v2"
        ws=Mock()
        ws.recv.side_effect=[json.dumps(f) for f in (
            {"event":"pusher:connection_established","data":"{}"},
            {"event":"pusher_internal:subscription_succeeded","channel":channel,"data":"{}"},
            {"event":"pusher:ping","data":{}},
            {"event":"App\\Events\\ChatMessageEvent","channel":channel,"data":{"id":"m1","sender":{"username":"viewer"},"content":"hello"}}
        )]
        with patch.object(room,"active",side_effect=[True,True,True,True,False]):
            room.consume(ws,channel)
        self.assertEqual(room.state,"connected")
        self.assertEqual(room.messages[0]["content"],"hello")
        self.assertEqual(json.loads(ws.send.call_args_list[0].args[0]),{"event":"pusher:subscribe","data":{"auth":"","channel":channel}})
        self.assertEqual(json.loads(ws.send.call_args_list[1].args[0])["event"],"pusher:pong")
