globalThis.AAByProgress = {
 stage(task) {
  if(task?.status==='completed')return 3;
  return ({clarify:0,prepare:1,verify:2,done:3})[task?.stage]??0;
 },
 status(task) {
  return ({in_progress:'Разбираемся с задачей',needs_context:'Нужно уточнение',waiting_user:'Твой следующий шаг',waiting_service:'Ждём ответ сервиса',completed:'Запрос проверен',failed:'Нужна повторная попытка'})[task?.status]||'Готов помочь';
 },
 event(name) {
  return ({'run.started':'Разбираюсь с вопросом…','tool.started':'Проверяю инструкции и данные…','tool.finished':'Информация получена','research.started':'Сопоставляю инструкции…','research.finished':'Инструкции проверены','run.succeeded':'Подсказка готова','run.failed':'Не удалось завершить проверку'})[name]||'';
 },
 error(code) {
  if(code==='unauthorized')return 'Не удалось войти. Проверь выбранного тестового пользователя.';
  if(['knowledge_forbidden','operation_forbidden'].includes(code))return 'Это действие недоступно. Обратись к наставнику.';
  if(code==='session_not_found')return 'Этот диалог недоступен. Начни новый диалог своего пользователя.';
  if(code?.includes('timeout'))return 'Ответ задержался. Попробуй ещё раз — твой вопрос сохранён.';
  return 'Не удалось получить ответ. Проверь соединение и попробуй ещё раз.';
 }
};
