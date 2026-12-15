import unittest

from defusedxml.common import DTDForbidden

from tools.timetable_source_index import extract_bbox_pages


class BboxXmlTests(unittest.TestCase):
    def test_parses_text_from_pdftotext_xml(self):
        document = (
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            '<page width="100" height="100">'
            '<word xMin="10" yMin="20" xMax="30" yMax="25">Room</word>'
            '</page></body></html>'
        )
        self.assertEqual(
            extract_bbox_pages(document),
            [[(10.0, 20.0, 30.0, 25.0, "Room")]],
        )

    def test_rejects_document_type_and_entities(self):
        document = '<!DOCTYPE html [<!ENTITY data SYSTEM "file:///etc/passwd">]><html>&data;</html>'
        with self.assertRaises(DTDForbidden):
            extract_bbox_pages(document)


if __name__ == "__main__":
    unittest.main()
