"""Context ownership witnesses without requiring an OpenGL display."""
from types import SimpleNamespace
from unittest.mock import Mock
from midi_studio.ui import viewport_3d as v


def owner():
    o = SimpleNamespace(_label_tex_cache={1:(21,1,1)},
        _retired_label_textures=[], _gl_ready=True, _resource_context=Mock(),
        makeCurrent=Mock(), doneCurrent=Mock(), _release_gl_resources=Mock())
    for i, name in enumerate(("_bar_prog", "_line_prog", "_label_prog",
        "_cube_vbo", "_inst_vbo", "_line_vbo", "_label_vbo",
        "_bar_vao", "_line_vao", "_label_vao"), 1):
        setattr(o, name, i)
    o._clear_label_cache=lambda: v.SequenceViewport3D._clear_label_cache(o)
    o._delete_retired_label_textures=lambda: v.SequenceViewport3D._delete_retired_label_textures(o)
    return o


def test_document_invalidation_defers_gl(monkeypatch):
    o=owner(); delete=Mock(); monkeypatch.setattr(v,"glDeleteTextures",delete)
    o._clear_label_cache(); o._clear_label_cache()
    delete.assert_not_called()
    assert o._retired_label_textures == [21] and not o._label_tex_cache
    o._delete_retired_label_textures()
    assert not o._retired_label_textures and delete.call_count == 1


def test_release_current_context(monkeypatch):
    o=owner(); context=o._resource_context
    monkeypatch.setattr(v,"QOpenGLContext",SimpleNamespace(currentContext=lambda:context))
    for name in ("glDeleteTextures","glDeleteProgram","glDeleteBuffers","glDeleteVertexArrays","glUseProgram"):
        monkeypatch.setattr(v,name,Mock())
    v.SequenceViewport3D._release_gl_resources(o)
    assert v.glDeleteProgram.call_count==3
    v.glDeleteBuffers.assert_called_once_with(4,[4,5,6,7])
    v.glDeleteVertexArrays.assert_called_once_with(3,[8,9,10])
    assert v.glDeleteTextures.call_count==1
    assert not o._gl_ready and o._resource_context is None and o._bar_prog==0
    o.makeCurrent.assert_not_called(); o.doneCurrent.assert_not_called()
    v.SequenceViewport3D._release_gl_resources(o)
    assert v.glDeleteProgram.call_count==3


def test_release_without_current_context(monkeypatch):
    o=owner()
    monkeypatch.setattr(v,"QOpenGLContext",SimpleNamespace(currentContext=lambda:None))
    for name in ("glDeleteTextures","glDeleteProgram","glDeleteBuffers","glDeleteVertexArrays","glUseProgram"):
        monkeypatch.setattr(v,name,Mock())
    v.SequenceViewport3D._release_gl_resources(o)
    o.makeCurrent.assert_called_once(); o.doneCurrent.assert_not_called()
    v.glDeleteTextures.assert_not_called(); v.glDeleteProgram.assert_not_called()
    assert o._resource_context is None and not o._label_tex_cache and not o._gl_ready
