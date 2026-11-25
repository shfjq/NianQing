// Only in the instrumentation APK. No access to an answer key or real participant data.
(()=> {
  const task=document.querySelector('#task'), title=document.querySelector('#taskTitle').textContent;
  function choose(field,value) {task.querySelector('input[data-field="'+field+'"][value="'+value+'"]').click();}
  function text(field,value){const el=task.querySelector('[data-field="'+field+'"]');el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));}
  if (title.includes('多大帮助')) choose('value','0');
  else if (title.includes('都看过')) choose('value','yes');
  else if (title.includes('这句话有根据')) choose('value','supported');
  else if (task.querySelector('input[value="none"]')) choose('value','none');
  else if (task.querySelector('input[data-field="refs"]')) {
    if (!task.querySelector('input:checked')) task.querySelector('input[data-field="refs"]').click();
  } else if(task.querySelector('input[value="无权访问"]')) choose('value','无权访问');
  else if(task.querySelector('input[type=radio]')) task.querySelector('input[type=radio]').click();
  else if(task.querySelector('textarea[data-field=value]')) text('value','TEST_ONLY 合成答卷，核验文件交接。');
  document.querySelector('#next').click();
  if(document.querySelector('#error').textContent) throw Error(document.querySelector('#error').textContent);
})()
