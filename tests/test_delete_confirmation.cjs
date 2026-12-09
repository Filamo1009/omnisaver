const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

for (const [template, name] of [
  ['tasks.html', 'deleteTask'],
  ['saved.html', 'deleteTweetFromList'],
  ['tweet_display.html', 'deleteTweet'],
]) {
  const html = fs.readFileSync(`templates/${template}`, 'utf8');
  const source = html.match(new RegExp(`    function ${name}\\([^]*?^    }`, 'm'))?.[0];
  assert(source, `${name} missing`);
  let confirmed = false, requests = 0;
  const button = { innerHTML: 'Delete', disabled: false };
  const context = {
    confirm: () => confirmed,
    fetch: () => { requests++; return new Promise(() => {}); },
    btnSpinner: () => () => {},
    document: { querySelector: () => button },
  };
  const deleteFn = vm.runInNewContext(`${source.replace('{{ task_id }}', '7')}; ${name}`, context);
  deleteFn(7, button);
  assert.equal(requests, 0, `${name} sent a request after cancel`);
  confirmed = true;
  deleteFn(7, button);
  assert.equal(requests, 1, `${name} did not send a request after confirm`);
}
console.log('3 dashboard delete paths: cancel blocks request, confirm sends request');
