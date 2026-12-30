"""Optional output witnesses in the child process. An unsupported save requires a reread.

These run inside the script's existing permissions. They cannot establish authority or
ownership for cleanup. Only the matching digest of a previously observed file is useful.
"""

from pathlib import Path


def preload(script: Path, scratch: Path, env: dict[str, str]) -> list[str]:
    """The probe is executable input. Only its receipts belong in writable TEMP."""
    env["COSCRIBE_OUTPUT_DIR"] = str(scratch)
    if script.suffix == ".py":
        script.with_name("output.py").write_text(PYTHON, encoding="utf-8")
        return ["--office-outputs"]
    probe = script.with_name("output.cjs")
    probe.write_text(NODE, encoding="utf-8")
    return ["--require", str(probe)]


# openpyxl, python-docx and python-pptx finish their ZIP on close. A duplicate handle stays on that
# archive even if a different writer has already replaced the directory entry.
PYTHON = r"""
import base64, hashlib, os, zipfile

output_dir = os.environ['COSCRIBE_OUTPUT_DIR']

def label(digest):
    return base64.urlsafe_b64encode(digest.digest()).rstrip(b'=').decode('ascii')

close = zipfile.ZipFile.close
def observed_close(archive):
    stream = archive.fp
    name = getattr(stream, 'name', None)
    office = isinstance(name, str) and name.lower().endswith(('.xlsx', '.pptx', '.docx'))
    if not office or archive.mode != 'w' or getattr(archive, '_filePassed', True):
        return close(archive)
    try:
        handle = os.fdopen(os.dup(stream.fileno()), 'rb')
    except (OSError, ValueError, AttributeError):
        return close(archive)
    with handle:
        result = close(archive)
        try:
            path = os.path.normcase(os.path.realpath(name))
            key = label(hashlib.sha256(path.encode()))
            digest = hashlib.sha256()
            handle.seek(0)
            for block in iter(lambda: handle.read(65536), b''):
                digest.update(block)
            marker = os.path.join(output_dir, key + '.' + label(digest))
            open(marker, 'xb').close()
        except (OSError, ValueError):
            pass
        return result

zipfile.ZipFile.close = observed_close
"""

# A destination read after copyFileSync could belong to a different writer.
# The container can write a file without being able to inspect the final path.
# Resolve the spelling here. The host checks the actual binding before adoption.
NODE = r"""
const fs = require('fs'), path = require('path'), crypto = require('crypto')
const outputDir = process.env.COSCRIBE_OUTPUT_DIR
const sha = data => crypto.createHash('sha256').update(data).digest('base64url')
const office = target => typeof target === 'string' && /\.(xlsx|pptx|docx)$/i.test(target)
function mark(target, digest) {
    if (!digest) return
    try {
        const name = path.resolve(target)
        const key = sha(process.platform === 'win32' ? name.toLowerCase() : name)
        const marker = path.join(outputDir, key + '.' + digest)
        fs.closeSync(fs.openSync(marker, 'wx'))
    } catch {}
}
const copy = fs.copyFileSync
fs.copyFileSync = function(source, target, ...options) {
    let digest
    if (office(target)) {
        try {
            if (fs.statSync(source).isFile()) {
                const hash = crypto.createHash('sha256'), block = Buffer.alloc(65536)
                const fd = fs.openSync(source, 'r')
                try {
                    let count
                    while ((count = fs.readSync(fd, block))) hash.update(block.subarray(0, count))
                    digest = hash.digest('base64url')
                } finally { fs.closeSync(fd) }
            }
        } catch {}
    }
    const result = copy(source, target, ...options)
    mark(target, digest)
    return result
}
const written = (target, data) => office(target) && data instanceof Uint8Array && sha(data)
const write = fs.writeFileSync, save = fs.promises.writeFile
fs.writeFileSync = function(target, data, ...options) {
    const digest = written(target, data)
    const result = write(target, data, ...options)
    mark(target, digest)
    return result
}
fs.promises.writeFile = async function(target, data, ...options) {
    const digest = written(target, data)
    const result = await save(target, data, ...options)
    mark(target, digest)
    return result
}
"""
