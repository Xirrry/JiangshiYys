import {createApp} from 'vue';
import FirstUseGate from './FirstUseGate.vue';
import './style.css';
import './workspace-layout.css';
import './skins.js';
import './desktop-ui.css';
if (new URLSearchParams(location.search).has('detached')) {
  import('./DetachedPage.vue').then(({default: Page})=>createApp(Page).mount('#app'));
} else {
  createApp(FirstUseGate).mount('#app');
}
