import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import pytest
from dashboard_fields import validate_patch, FIELDS
from nexus_welcome_links import button_options, channel_link, CHANNEL_KEYS
from nexus_delegation import SAFE_SETTINGS

ID=123456789012345678
GID=987654321012345678

class Guild:
    id=GID
    me=object()
    def __init__(self, visible=True):
        self.channel=NS(id=ID, permissions_for=lambda _: NS(view_channel=visible,send_messages=False))
        self.text_channels=[self.channel]
    def get_channel(self,id):
        return self.channel if id==ID else None

@pytest.mark.parametrize('kind',['welcome','goodbye'])
def test_config_and_url(kind):
    g=Guild()
    cfg=validate_patch({kind+'_button_channel':str(ID),kind+'_button_label':'  Ir a reglas  '})
    assert cfg[kind+'_button_channel']==ID
    assert channel_link(g,cfg,kind)==('Ir a reglas',f'https://discord.com/channels/{GID}/{ID}')
    assert channel_link(g,{kind+'_button_channel':ID},kind)[0]=='Ir al canal'
    assert validate_patch({kind+'_button_channel':None})=={kind+'_button_channel':None}
    assert channel_link(g,{},kind) is None
    assert channel_link(g,{kind+'_button_channel':ID+1},kind) is None
    assert channel_link(Guild(False),cfg,kind) is None
    g.text_channels=[]
    assert channel_link(g,cfg,kind) is None
    assert kind+'_button_label' in SAFE_SETTINGS
    assert kind+'_button_channel' in SAFE_SETTINGS

@pytest.mark.parametrize('kind',['welcome','goodbye'])
def test_native_view(kind):
    g=Guild(); fake=NS(ui=NS(View=Mock(),Button=Mock()),ButtonStyle=NS(link=5))
    with patch.dict('sys.modules',{'discord':fake}):
        assert button_options(g,{},kind)=={}
        result=button_options(g,{kind+'_button_channel':ID,kind+'_button_label':'Chat'},kind)
        fake.ui.View.assert_called_once_with(timeout=None)
        fake.ui.Button.assert_called_once_with(style=5,label='Chat',url=f'https://discord.com/channels/{GID}/{ID}')
        fake.ui.View.return_value.add_item.assert_called_once_with(fake.ui.Button.return_value)
        assert result=={'view':fake.ui.View.return_value}

@pytest.mark.parametrize('patch_value',[{'welcome_button_label':'x'*81},{'goodbye_button_label':'x\ny'},{'welcome_button_channel':'https://example.com'},{'goodbye_button_channel':'abc'},{'welcome_button_channel':'²'*18}])
def test_reject_invalid(patch_value):
    with pytest.raises(ValueError): validate_patch(patch_value)

def test_integration_wiring():
    source=Path('bot.py').read_text()
    tree=ast.parse(source)
    for name,channel in [('send_standard_welcome','welcome_channel'),('on_member_remove','goodbye_channel'),('cmd_test_welcome','channel')]:
        fn=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name==name)
        sends=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='send' and isinstance(n.func.value,ast.Name) and n.func.value.id==channel and any(k.arg is None and isinstance(k.value,ast.Name) and k.value.id=='link_opts' for k in n.keywords)]
        assert len(sends)==2
    from jinja2 import Environment
    Environment().parse(Path('templates/server.html').read_text())
    for k in CHANNEL_KEYS: assert FIELDS[k][2]=='channel'
