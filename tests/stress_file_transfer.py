"""Opt-in TLS loopback stress test. Run with .venv/bin/python -m tests.stress_file_transfer.

The maximum-size case needs about 2 GB of free temporary space.
"""
import hashlib
import os
import socket
import time
import unittest
from unittest.mock import patch

from tests import test_file_transfer as fixture
from deskpet.network import file_transfer as ft


def digest(path):
    """读取文件内容并返回用于一致性比较的二进制 SHA-256 摘要。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


class TransferStress(unittest.TestCase):
    def setUp(self):
        """建立隔离的发送与接收测试端点，并登记资源清理。"""
        self.link = fixture.FileTransferTest()
        self.link.setUpClass()
        self.addCleanup(self.link.doCleanups)
        self.link.setUp()

    def test_shared_upload_budget(self):
        """验证并发批次共享发送带宽限额，且接收文件校验一致。"""
        link = self.link
        link.rx.offered.connect(lambda key, who, files: link.rx.accept(key, link.shelf))
        batches = []
        for i in range(8):
            batch = []
            for j in range(8):
                path = link.folder/f"{i}-{j}.bin"
                path.write_bytes(os.urandom(1024**2))
                batch.append(path)
            batches.append(batch)
        start = time.monotonic()
        for batch in batches:
            link.tx.send(link.right.identity, batch)
        link.until(lambda: len(link.sent) == len(link.saved) == len(batches), 90)
        elapsed = time.monotonic()-start
        self.assertLessEqual(64*1024**2/elapsed, ft.UPLOAD_BYTES_PER_SECOND*1.02)
        self.assertFalse(link.errors)
        for batch in batches:
            for path in batch:
                self.assertEqual(digest(path), digest(link.shelf/path.name))

    def test_max_file_after_connection_loss(self):
        """验证达到大小上限的文件遇到断线后能从正确的偏移续传。"""
        link = self.link
        path = link.folder/"limit.bin"
        with path.open("wb") as stream:
            stream.truncate(ft.MAX_FILE_SIZE)
        offsets = []
        receive = ft._recv

        def interrupt_once(sock, maximum=ft.MAX_HEADER):
            """在第一条续传应答后模拟连接中断，并记录每次协商的字节偏移。"""
            msg = receive(sock, maximum)
            if msg.get("type") == "next":
                offsets.append(msg["offset"])
                if len(offsets) == 1:
                    for _ in range(8):
                        sock.sendall(bytes(ft.CHUNK))
                    sock.shutdown(socket.SHUT_WR)
                    raise ConnectionResetError("simulated link loss")
            return msg

        with patch("deskpet.network.file_transfer._recv", interrupt_once):
            key = link.send([path])
            link.until(lambda: key in link.sent and link.saved, 320)
        self.assertEqual(offsets, [0, 8*ft.CHUNK])
        self.assertEqual(digest(path), digest(link.saved[0][0]))
        self.assertEqual(len(link.saved), 1)


if __name__ == "__main__":
    unittest.main()
