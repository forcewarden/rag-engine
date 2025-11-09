import { useApp } from '../contexts/AppContext';

const TabNavigation = () => {
  const { currentTab, switchTab } = useApp();

  const tabs = [
    { id: 'chat', label: 'Notebooks' },
    { id: 'create-notebook', label: 'Create Notebook' },
  ];

  return (
    <div className="w-full bg-white border-b border-gray-100">
      <div className="max-w-7xl mx-auto px-6">
        <nav className="flex gap-8">
          {tabs.map(tab => (
            <button
              key={tab.id}
              className={`py-4 text-sm font-normal transition-colors relative cursor-pointer ${
                currentTab === tab.id
                  ? 'text-gray-900'
                  : 'text-gray-600 hover:text-gray-900'
              }`}
              onClick={() => switchTab(tab.id)}
            >
              {tab.label}
              {currentTab === tab.id && (
                <span className="absolute bottom-0 left-0 right-0 h-[1px] bg-gray-900"></span>
              )}
            </button>
          ))}
        </nav>
      </div>
    </div>
  );
};

export default TabNavigation;

