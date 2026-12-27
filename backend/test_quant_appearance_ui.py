"""Desk appearance setting restores scoped accent choice without changing wallpaper."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest


class QuantAppearanceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for appearance control")
    def test_palette_setting_is_real_scoped_and_reset_on_owner_change(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        from gb_backend.web.desk.quant_terminal_theme import CSS
        doc,_=quant_lab_preview_document()
        settings=doc.split('id="t-settings"',1)[1].split('</section>',1)[0]
        self.assertIn('id="quantAccentPalette"',settings)
        self.assertIn('id="quantChartTheme"',settings)
        self.assertIn('<option value="dark">Dark</option><option value="light">Light</option>',settings)
        for choice,label in [('default','Current default'),('emerald','Emerald'),('cyan','Cyan'),('amber','Amber')]:
            self.assertIn(f'<option value="{choice}">{label}</option>',settings)
        for palette in ('emerald','cyan','amber'):
            match=re.search(r':root\[data-quant-palette='+palette+r'\]\{([^}]+)\}',CSS)
            self.assertIsNotNone(match)
            self.assertIn('--qt-amber:',match[1]);self.assertIn('--qt-focus:',match[1])
            self.assertNotIn('--ln2:',match[1]);self.assertNotIn('background-image:',match[1])
        self.assertIn('color:var(--qt-selected)',CSS)
        self.assertIn('--qt-selected:#31ca8b',CSS)
        s=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=s[s.index("const quantAppearance=(()=>{"):s.index("function showQuantAuth(")]
        fixture=r"""
const assert=require('node:assert/strict');
const picker={value:'default'},chartPicker={value:'dark'},root={dataset:{theme:'prior',other:'untouched'}},events=[];
const document={documentElement:root,dispatchEvent:event=>events.push(event.type)},$=id=>id==='#quantChartTheme'?chartPicker:picker;
let owner='owner',gbQuantPage='settings';
const quantSession={account:()=>owner};
"""
        test=r"""
for(const value of ['emerald','cyan','amber']){
 picker.value=value;picker.onchange();assert.equal(root.dataset.quantPalette,value);
 assert.equal(root.dataset.theme,'prior');assert.equal(root.dataset.other,'untouched');
}
picker.value='unknown';picker.onchange();assert.equal(root.dataset.quantPalette,'amber');assert.equal(picker.value,'amber');
gbQuantPage='home';picker.value='cyan';picker.onchange();assert.equal(root.dataset.quantPalette,'amber');assert.equal(picker.value,'amber');
gbQuantPage='settings';owner=null;picker.value='emerald';picker.onchange();assert.equal(root.dataset.quantPalette,'amber');
quantAppearance.reset();assert.equal(root.dataset.quantPalette,undefined);assert.equal(picker.value,'default');
owner='new-owner';picker.value='cyan';picker.onchange();assert.equal(root.dataset.quantPalette,'cyan');
picker.value='default';picker.onchange();assert.equal(root.dataset.quantPalette,undefined);
chartPicker.value='light';chartPicker.onchange();assert.equal(root.dataset.quantChartTheme,'light');
assert.deepEqual(events,['gb-chart-theme-change']);
quantAppearance.reset();assert.equal(root.dataset.quantChartTheme,undefined);assert.equal(chartPicker.value,'dark');
assert.deepEqual(events,['gb-chart-theme-change','gb-chart-theme-change']);
"""
        result=subprocess.run(["node"],input=fixture+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
