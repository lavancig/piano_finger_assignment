import json

orig = json.load(open('data/orig.json'))
test = json.load(open('data/test.json'))

print('=== Structure Comparison ===\n')

print('supportingTracks notes fields:')
print(f'  orig: {list(orig["supportingTracks"][0]["notes"][0].keys())}')
print(f'  test: {list(test["supportingTracks"][0]["notes"][0].keys())}')

print('\nsupportingTracks keys:')
print(f'  orig: {list(orig["supportingTracks"][0].keys())}')
print(f'  test: {list(test["supportingTracks"][0].keys())}')

print('\ntracksV2.right[0] keys:')
print(f'  orig: {list(orig["tracksV2"]["right"][0].keys())}')
print(f'  test: {list(test["tracksV2"]["right"][0].keys())}')

print('\ntracksV2.right note keys:')
orig_note_keys = list(orig["tracksV2"]["right"][0]["notes"][0].keys())
test_note_keys = list(test["tracksV2"]["right"][0]["notes"][0].keys())
print(f'  orig: {orig_note_keys}')
print(f'  test: {test_note_keys}')

print('\nMissing keys in test notes:')
missing = [k for k in orig_note_keys if k not in test_note_keys]
print(f'  {missing if missing else "None"}')

print('\nExtra keys in test notes:')
extra = [k for k in test_note_keys if k not in orig_note_keys]
print(f'  {extra if extra else "None"}')

print('\nTop-level keys:')
print(f'  orig: {list(orig.keys())}')
print(f'  test: {list(test.keys())}')

print('\nMissing top-level keys in test:')
missing_top = [k for k in orig.keys() if k not in test.keys()]
print(f'  {missing_top if missing_top else "None"}')

print('\nExtra top-level keys in test:')
extra_top = [k for k in test.keys() if k not in orig.keys()]
print(f'  {extra_top if extra_top else "None"}')
