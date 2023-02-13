import ast
import contextlib
import itertools
import linecache
import re
import six

import asttokens

import textbuilder

DOLLAR_REGEX = re.compile(r'\$(?=[a-zA-Z_][a-zA-Z_0-9]*)')

def replace_dollar_attrs(formula):
  """
  Translates formula "$" expression into rec. expression. This is extracted from the
  make_formula_body function.
  """
  formula_builder_text = textbuilder.Text(formula)
  tmp_patches = textbuilder.make_regexp_patches(formula, DOLLAR_REGEX, 'DOLLAR')
  tmp_formula = textbuilder.Replacer(formula_builder_text, tmp_patches)
  atok = asttokens.ASTTokens(tmp_formula.get_text(), parse=True)
  if not atok.tree:
    return formula
  patches = []
  for node in ast.walk(atok.tree):
    if isinstance(node, ast.Name) and node.id.startswith('DOLLAR'):
      
      input_pos = tmp_formula.map_back_offset(node.first_token.startpos) # type: ignore
      m = DOLLAR_REGEX.match(formula, input_pos)
      if m:
        patches.append(textbuilder.make_patch(formula, m.start(0), m.end(0), 'rec.'))
  final_formula = textbuilder.Replacer(formula_builder_text, patches)
  return final_formula.get_text()