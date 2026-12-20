#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests for `commit --paths-from`; synthetic repositories on a local disk, no network."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TOOL = HERE / 'bin' / 'wombat-gate'
BOM = b'\xef\xbb\xbf'.decode('utf-8')


class PathsFromTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wombat-paths-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('GIT_', 'WOMBAT_')) and k != 'CLAUDECODE'}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                        GIT_AUTHOR_NAME='test', GIT_AUTHOR_EMAIL='test@example.invalid',
                        GIT_COMMITTER_NAME='test', GIT_COMMITTER_EMAIL='test@example.invalid',
                        WOMBAT_STATE_DIR=str(self.root / 'state'), PYTHONDONTWRITEBYTECODE='1')
        self.git('init', '-q', '-b', 'main')
        self.write('old.txt', 'old\n')
        self.write('gone.txt', 'gone\n')
        self.write('other.txt', 'other\n')
        self.git('add', '--', '.')
        self.git('commit', '-qm', 'base')
        self.base = self.git('rev-parse', 'HEAD')

    def write(self, name, text):
        p = self.repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def git(self, *args):
        r = subprocess.run(['git', *args], cwd=self.repo, env=self.env, text=True, encoding='utf-8',
                           capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def gate(self, *args, cwd=None, stdin=''):
        return subprocess.run([sys.executable, str(TOOL), *args], cwd=cwd or self.repo, env=self.env, text=True,
                              encoding='utf-8', input=stdin, capture_output=True, timeout=300)

    def listing(self, lines, end='\n'):
        p = self.root / 'list.txt'
        p.write_bytes(end.join(lines).encode('utf-8') + end.encode())
        return str(p)

    def committed(self):
        out = subprocess.run(['git', 'diff-tree', '--no-commit-id', '--no-renames', '--name-only', '-r', '-z', 'HEAD'],
                             cwd=self.repo, env=self.env, capture_output=True, check=True).stdout
        return set(out.decode('utf-8').rstrip('\0').split('\0'))   # names may start or end with a space

    def assert_untouched(self):
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')

    def check_long_list(self, mode):
        """More path bytes than one command line takes: adds, edits, deletions, and renames
        whose two ends are far apart in the list."""
        self.env['WOMBAT_COMMIT_MODE'] = mode
        pad = 'a-rather-long-directory-name-to-fill-the-command-line/' * 2
        old = [pad + 'a/f%04d.txt' % i for i in range(1200)]
        for i, p in enumerate(old):
            self.write(p, 'content %d\n' % i)
        self.git('add', '--', pad + 'a')
        self.git('commit', '-qm', 'many')
        for i, p in enumerate(old[:400]):
            self.write(p, 'edited %d\n' % i)
        for p in old[400:800]:
            (self.repo / p).unlink()
        new = [pad + 'z/r%04d.txt' % i for i in range(400)]
        (self.repo / pad / 'z').mkdir()
        for a, b in zip(old[800:], new):
            (self.repo / a).rename(self.repo / b)
        added = [pad + 'm/n%04d.txt' % i for i in range(1700)]
        for i, p in enumerate(added):
            self.write(p, 'brand new file number %d\n' % i)
        self.write(pad + 'm/not-listed.txt', 'x\n')
        self.write('other.txt', 'staged by someone else\n')
        self.git('add', '--', 'other.txt')
        foreign = self.git('ls-files', '-s', '--', 'other.txt')
        paths = old + added + new
        self.assertGreater(sum(len(p) + 9 for p in paths), 256 * 1024)
        head, index = self.git('rev-parse', 'HEAD'), (self.repo / '.git/index').read_bytes()
        lst = self.listing(paths)
        dry = self.gate('commit', '-n', '-m', 'x', '--paths-from', lst)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn('新增 (added) 2100 / 修改 (modified) 400 / 删除 (deleted) 800; total=3300', dry.stdout)
        self.assertIn('删 400 / 改名 400 / 改 2100; files=3300; named=3300', dry.stdout)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git/index').read_bytes(), index)
        r = self.gate('commit', '-m', 'x', '--expect-files', '3300', '--paths-from', lst)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.committed(), set(paths))
        self.assertEqual(self.git('ls-files', '-s', '--', 'other.txt'), foreign)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'other.txt')
        again = self.gate('commit', '-m', 'x', '--paths-from', self.listing(old[:400] + added + new))
        self.assertEqual(again.returncode, 3, again.stderr)
        self.assertLess(len(again.stderr), 5000)

    def test_long_list_fast(self):
        self.check_long_list('fast')

    def test_long_list_classic(self):
        self.check_long_list('classic')

    def test_long_list_failed_hook_restores_index(self):
        hook = self.repo / '.git/hooks/pre-commit'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\nexit 1\n')
        hook.chmod(0o755)
        paths = ['d/' + 'x' * 120 + '%04d' % i for i in range(3000)]
        for p in paths:
            self.write(p, 'x\n')
        r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(paths))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assert_untouched()

    def test_literal_names(self):
        names = ['with space.txt', ' leading and trailing ', '目录 一/中文 笔记.md', 'back\\slash.txt',
                 'win\\dir\\new.txt', '"quoted".txt', "it's.txt", '[x].txt', '-dash.txt', '#hash.txt']
        self.write('not-listed.txt', 'x')
        lines = ['# a comment', '', '   '] + names[:-1] + ['./#hash.txt', 'with space.txt']
        for mode in ('fast', 'classic'):
            self.env['WOMBAT_COMMIT_MODE'] = mode
            for n in names:
                self.write(n, n + mode)
            r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(lines))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.committed(), set(names))

    def test_bom_and_crlf(self):
        self.write('笔记.md', 'x')
        self.write('b.txt', 'x')
        r = self.gate('commit', '-m', 'x', '--paths-from', self.listing([BOM + '笔记.md', '', 'b.txt'], '\r\n'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.committed(), {'笔记.md', 'b.txt'})

    def test_missing_path_refuses_everything(self):
        self.write('new.txt', 'x')
        (self.repo / 'gone.txt').unlink()
        lst = self.listing(['new.txt', 'gone.txt', '没有 这个.txt', 'nodir/nofile'])
        for extra in ([], ['-n'], ['--expect-files', '2']):
            r = self.gate('commit', '-m', 'x', '--paths-from', lst, *extra)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn('2 of 4', r.stderr)
            self.assertIn('"没有 这个.txt"', r.stderr)
            self.assertIn('"nodir/nofile"', r.stderr)
            self.assertNotIn('"gone.txt"', r.stderr)
            self.assert_untouched()

    def test_missing_path_on_command_line_refused_too(self):
        self.write('new.txt', 'x')
        r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(['new.txt']), '--', 'typo.txt')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('"typo.txt"', r.stderr)
        self.assert_untouched()

    def test_mixed_with_command_line(self):
        self.write('new.txt', 'x')
        self.write('old.txt', 'changed')
        self.write('d/in.txt', 'x')
        self.git('rm', '-q', '--', 'gone.txt')
        lst = self.listing(['new.txt', 'gone.txt', 'd/in.txt'])
        r = self.gate('commit', '-n', '-m', 'x', '--paths-from', lst, '--', 'old.txt', 'd')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('新增 (added) 2 / 修改 (modified) 1 / 删除 (deleted) 1; total=4', r.stdout)
        r = self.gate('commit', '-m', 'x', '--paths-from', lst, '--', 'old.txt', 'd')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.committed(), {'new.txt', 'gone.txt', 'old.txt', 'd/in.txt'})

    def test_stdin_and_subdirectory(self):
        self.write('sub/a.txt', 'x')
        r = self.gate('commit', '-m', 'x', '--paths-from', '-', cwd=self.repo / 'sub', stdin='a.txt\n../old.txt\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.committed(), {'sub/a.txt'})

    def test_deleted_files_do_not_trip_the_directory_limit(self):
        self.env['WOMBAT_MAX_DIR_FILES'] = '5'
        names = ['d/%d.txt' % i for i in range(12)]
        for n in names:
            self.write(n, n)
        self.git('add', '--', 'd')
        self.git('commit', '-qm', 'd')
        self.base = self.git('rev-parse', 'HEAD')
        for n in names:
            (self.repo / n).unlink()
        r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(['d']))    # the directory still does
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assert_untouched()
        r = self.gate('commit', '-n', '-m', 'x', '--paths-from', self.listing(names))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.write('small/one.txt', 'x')
        r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(names + ['small']))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.committed(), set(names) | {'small/one.txt'})

    def test_path_rules_still_apply(self):
        self.write('new.txt', 'x')
        for bad in ('.', '*.txt', ':!new.txt', '../outside.txt'):
            r = self.gate('commit', '-m', 'x', '--paths-from', self.listing(['new.txt', bad]))
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assert_untouched()

    def test_usage_errors(self):
        self.write('new.txt', 'x')
        good = self.listing(['new.txt'])
        cases = [(['--paths-from', str(self.root / 'nope.txt')], 'cannot read'),
                 (['--paths-from', good, '--allow-broad'], '--allow-broad'),
                 (['--paths-from', '-', '-F', '-'], 'stdin'),
                 (['--paths-from', '-'], 'names no paths'),
                 (['--paths-from', good, '--'], 'unset')]
        for argv, text in cases:
            r = self.gate('commit', '-m', 'x', *argv)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn(text, r.stderr)
            self.assert_untouched()
        r = self.gate('commit', '-m', 'x', '--paths-from', '-', stdin='new.txt\0old.txt\0')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('NUL', r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
