import tempfile
import unittest
from unittest.mock import patch

from services.media_downloader import MediaDownloader


class XMediaQualityTest(unittest.TestCase):
    def test_x_images_and_avatars_use_original_urls(self):
        downloader = MediaDownloader()
        calls = []

        def download(url, path, show_progress=False):
            calls.append(url)
            return True

        with tempfile.TemporaryDirectory() as directory, patch.object(downloader, '_download_file', side_effect=download):
            images = downloader.download_images([
                'https://pbs.twimg.com/media/ABC.jpg',
                'https://pbs.twimg.com/media/DEF?format=png&name=small',
                'https://example.com/media/ABC.jpg?name=small',
            ], directory)
            avatars = downloader.download_avatars([
                'https://pbs.twimg.com/profile_images/123/abc_normal.jpg',
            ], directory)
        self.assertEqual(calls, [
            'https://pbs.twimg.com/media/ABC.jpg?name=orig',
            'https://pbs.twimg.com/media/DEF?format=png&name=orig',
            'https://example.com/media/ABC.jpg?name=small',
            'https://pbs.twimg.com/profile_images/123/abc.jpg',
        ])
        self.assertEqual([image.filename for image in images], ['image_01.jpg', 'image_02.png', 'image_03.jpg'])
        self.assertEqual(avatars[0].url, calls[-1])

    def test_original_failure_falls_back_to_source(self):
        downloader = MediaDownloader()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            downloader, '_download_file', side_effect=[False, True]
        ) as download:
            images = downloader.download_images(['https://pbs.twimg.com/media/ABC.jpg?name=small'], directory)
        self.assertEqual([call.args[0] for call in download.call_args_list], [
            'https://pbs.twimg.com/media/ABC.jpg?name=orig',
            'https://pbs.twimg.com/media/ABC.jpg?name=small',
        ])
        self.assertEqual(images[0].url, 'https://pbs.twimg.com/media/ABC.jpg?name=small')


if __name__ == '__main__':
    unittest.main()
