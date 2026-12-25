// 使う側と同じ形。リポジトリの直下に置いてから使う (test-reusable.yml)
import tseslint from 'typescript-eslint';
import securityBase from './configs/eslint.config.base.mjs';

export default [...securityBase, ...tseslint.configs.recommended];
