# Keep oriented JPEG and WebP photos upright in a Doc's Word export

A camera can store landscape pixels for a portrait photo and use EXIF metadata
to request a turn. Word export sized JPEGs using the unrotated pixels, and its
WebP-to-PNG conversion did not apply the turn. A Linux LibreOffice render of a
JPEG showed the picture sideways.

Apply the indicated rotation or reflection to the Word export copy before
fitting the picture into its paragraph or table. Use PNG for the normalized
pixels to avoid a second lossy encoding; this can increase the export size.
The original uploaded asset stays byte-for-byte unchanged. JPEGs with no
orientation or normal orientation are still embedded unchanged.

Checked the saved picture dimensions and pixels for both formats with and
without orientation and with each of the eight EXIF values, alt text, table-cell
fit, oriented CMYK JPEG and an already portrait WebP. Native Windows Word was
not tested.
